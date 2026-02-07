import os
from dataclasses import dataclass
from typing import List
from datetime import datetime, timezone

from flask import Flask, jsonify, request, render_template

import hashlib
import json

from electrs_client import ElectrsClient
from mempool_client import MempoolClient, PriceCache
from database import Database
from xpub_derivation import derive_addresses, derive_multisig_addresses_with_paths, parse_script_type_from_path, normalize_derivation_path
import re


app = Flask(__name__, static_folder="static", template_folder="templates")


# ----- BSMS Parser -----

def parse_bsms(content: str) -> dict:
    """
    Parse a BSMS (Bitcoin Secure Multisig Setup) file.

    BSMS format:
        Line 1: "BSMS 1.0"
        Line 2: Output descriptor (e.g., wsh(sortedmulti(2,[fp/path]xpub,...)))
        Line 3: Path restrictions (e.g., /0/*,/1/*)
        Line 4: First receive address (for verification)

    Returns:
        dict with keys: m, n, xpubs, derivation_paths, script_type, first_address

    Raises:
        ValueError if the BSMS content is invalid
    """
    lines = content.strip().split('\n')

    if len(lines) < 2:
        raise ValueError("Invalid BSMS file: expected at least 2 lines")

    # Line 1: Version check
    version_line = lines[0].strip()
    if not version_line.startswith("BSMS"):
        raise ValueError(f"Invalid BSMS file: expected 'BSMS' header, got '{version_line}'")

    # Line 2: Descriptor
    descriptor = lines[1].strip()

    # Determine script type from descriptor wrapper
    if descriptor.startswith("wsh("):
        script_type = "p2wsh"
    elif descriptor.startswith("sh(wsh("):
        script_type = "p2sh-p2wsh"
    elif descriptor.startswith("sh("):
        script_type = "p2sh"
    else:
        raise ValueError(f"Unknown descriptor type: {descriptor[:20]}...")

    # Extract sortedmulti content
    # Pattern: sortedmulti(M, key1, key2, ...)
    multi_match = re.search(r'sortedmulti\((\d+),(.+)\)\)', descriptor)
    if not multi_match:
        raise ValueError("Could not parse sortedmulti from descriptor")

    m = int(multi_match.group(1))
    keys_str = multi_match.group(2)

    # Parse each key: [fingerprint/path]xpub/<change>/*
    # Pattern: [fp/path]xpub/<0;1>/* or [fp/path]xpub
    key_pattern = re.compile(r'\[([a-fA-F0-9]+)/([^\]]+)\]([xyzXYZtuvw]pub[a-zA-Z0-9]+)(?:/<[^>]+>/\*)?')

    xpubs = []
    derivation_paths = []

    for match in key_pattern.finditer(keys_str):
        fingerprint = match.group(1)
        path = match.group(2)
        xpub = match.group(3)

        # Convert path from h notation to ' notation
        # e.g., 48h/0h/0h/2h -> 48'/0'/0'/2'
        path = path.replace('h', "'")
        full_path = f"m/{path}"

        xpubs.append(xpub)
        derivation_paths.append(full_path)

    if len(xpubs) < 2:
        raise ValueError(f"Expected at least 2 keys, found {len(xpubs)}")

    n = len(xpubs)

    if m > n:
        raise ValueError(f"Invalid M-of-N: {m}-of-{n}")

    # Line 3 & 4 are optional (path restrictions and first address)
    first_address = None
    if len(lines) >= 4:
        first_address = lines[3].strip()

    return {
        "m": m,
        "n": n,
        "xpubs": xpubs,
        "derivation_paths": derivation_paths,
        "script_type": script_type,
        "first_address": first_address,
        "descriptor": descriptor
    }


# ----- Configuration via environment variables -----

ELECTRS_HOST = os.environ.get("ELECTRS_HOST", "electrs.embassy")
ELECTRS_PORT = int(os.environ.get("ELECTRS_PORT", "50001"))
MEMPOOL_URL = os.environ.get("MEMPOOL_URL", "http://mempool.embassy:8080")
DATABASE_PATH = os.environ.get("DATABASE_PATH", "cost_basis.db")
TOR_PROXY_HOST = os.environ.get("TOR_PROXY_HOST", "127.0.0.1")
TOR_PROXY_PORT = int(os.environ.get("TOR_PROXY_PORT", "9050"))
DEFAULT_CURRENCY = os.environ.get("DEFAULT_CURRENCY", "USD")
DEFAULT_GAP_LIMIT = int(os.environ.get("GAP_LIMIT", "20"))
COST_BASIS_METHOD = os.environ.get("COST_BASIS_METHOD", "HIFO")

# ----- Initialize services -----

electrs = ElectrsClient(host=ELECTRS_HOST, port=ELECTRS_PORT,
                        tor_proxy_host=TOR_PROXY_HOST, tor_proxy_port=TOR_PROXY_PORT)
mempool = MempoolClient(base_url=MEMPOOL_URL,
                        tor_proxy_host=TOR_PROXY_HOST, tor_proxy_port=TOR_PROXY_PORT)
price_cache = PriceCache(mempool)
db = Database(DATABASE_PATH)


# ----- Data models -----

@dataclass
class Lot:
    id: int
    txid: str
    date: str
    amount_btc: float
    cost_basis_fiat: float
    currency: str

    @property
    def cost_per_btc(self) -> float:
        return self.cost_basis_fiat / self.amount_btc if self.amount_btc else 0.0


@dataclass
class Disposal:
    id: int
    txid: str
    date: str
    amount_btc: float
    proceeds_fiat: float
    currency: str


# ----- Lot selectors for different cost basis methods -----

def hifo_selector(available: List[Lot]) -> Lot:
    """Highest-In, First-Out: select lot with highest cost per BTC."""
    return max(available, key=lambda l: l.cost_per_btc)


def fifo_selector(available: List[Lot]) -> Lot:
    """First-In, First-Out: select earliest lot (lowest ID)."""
    return min(available, key=lambda l: l.id)


def lifo_selector(available: List[Lot]) -> Lot:
    """Last-In, First-Out: select latest lot (highest ID)."""
    return max(available, key=lambda l: l.id)


LOT_SELECTORS = {
    "HIFO": hifo_selector,
    "FIFO": fifo_selector,
    "LIFO": lifo_selector,
}


# ----- Cost basis matcher -----

def match_lots(lots: List[Lot], disposals: List[Disposal], method: str = "HIFO"):
    """
    Match lots to disposals using the specified method.

    Args:
        lots: List of received BTC lots
        disposals: List of BTC disposals (sends)
        method: Cost basis method - "HIFO", "FIFO", or "LIFO"

    Returns:
        Tuple of (events list, summary dict)
    """
    selector = LOT_SELECTORS.get(method, hifo_selector)
    working_lots = [Lot(**vars(l)) for l in lots]
    events = []
    total_btc_received = sum(l.amount_btc for l in lots)
    total_btc_spent = 0.0
    total_proceeds_fiat = 0.0
    total_cost_basis_fiat = 0.0
    total_gain_fiat = 0.0
    event_id = 0

    for lot in lots:
        events.append({
            "id": event_id,
            "txid": lot.txid,
            "date": lot.date,
            "type": "receive",
            "amount_btc": lot.amount_btc,
            "proceeds_fiat": 0.0,
            "cost_basis_fiat": lot.cost_basis_fiat,
            "gain_fiat": 0.0,
            "currency": lot.currency,
        })
        event_id += 1

    for disposal in disposals:
        remaining_to_match = disposal.amount_btc
        disposal_cost_basis = 0.0

        while remaining_to_match > 1e-12:
            available = [l for l in working_lots if l.amount_btc > 1e-12]
            if not available:
                raise ValueError("Not enough BTC in lots to satisfy disposal")

            lot = selector(available)

            amount_used = min(remaining_to_match, lot.amount_btc)
            if lot.amount_btc <= 0:
                break

            fraction = amount_used / lot.amount_btc
            cost_used = lot.cost_basis_fiat * fraction

            lot.amount_btc -= amount_used
            lot.cost_basis_fiat -= cost_used

            disposal_cost_basis += cost_used
            remaining_to_match -= amount_used

        proceeds = disposal.proceeds_fiat
        gain = proceeds - disposal_cost_basis

        events.append({
            "id": event_id,
            "txid": disposal.txid,
            "date": disposal.date,
            "type": "send",
            "amount_btc": disposal.amount_btc,
            "proceeds_fiat": proceeds,
            "cost_basis_fiat": disposal_cost_basis,
            "gain_fiat": gain,
            "currency": disposal.currency,
        })
        event_id += 1

        total_btc_spent += disposal.amount_btc
        total_proceeds_fiat += proceeds
        total_cost_basis_fiat += disposal_cost_basis
        total_gain_fiat += gain

    summary = {
        "total_btc_received": total_btc_received,
        "total_btc_spent": total_btc_spent,
        "receive_count": len(lots),
        "send_count": len(disposals),
        "total_proceeds_fiat": total_proceeds_fiat,
        "total_cost_basis_fiat": total_cost_basis_fiat,
        "total_gain_fiat": total_gain_fiat,
        "currency": lots[0].currency if lots else "USD",
        "method": method,
    }

    return events, summary


# ----- Transaction enrichment -----

def enrich_transactions(wallet_id, txids, electrs, db):
    """
    Fetch full transaction details from electrs, parse inputs/outputs,
    classify direction, and store enriched data.

    Returns the number of transactions successfully enriched.
    """
    wallet_addresses = db.get_wallet_address_set(wallet_id)
    if not wallet_addresses:
        return 0

    # Phase 1: Fetch all wallet transactions
    tx_cache = {}
    for txid in txids:
        try:
            tx_data = electrs.get_transaction(txid, verbose=True)
            if tx_data:
                tx_cache[txid] = tx_data
        except Exception:
            continue

    # Phase 2: Collect and fetch previous transactions for input resolution
    prev_txids_needed = set()
    for txid, tx_data in tx_cache.items():
        for vin in tx_data.get("vin", []):
            prev_txid = vin.get("txid")
            if prev_txid and prev_txid not in tx_cache:
                prev_txids_needed.add(prev_txid)

    for prev_txid in prev_txids_needed:
        try:
            tx_data = electrs.get_transaction(prev_txid, verbose=True)
            if tx_data:
                tx_cache[prev_txid] = tx_data
        except Exception:
            continue

    # Phase 3: Process each transaction
    enriched_count = 0
    for txid in txids:
        if txid not in tx_cache:
            continue

        tx_data = tx_cache[txid]
        db_tx = db.get_transaction_by_txid(wallet_id, txid)
        if not db_tx:
            continue

        transaction_id = db_tx["id"]

        # Extract timestamp
        timestamp = tx_data.get("time") or tx_data.get("blocktime")

        # Clear existing inputs/outputs for safe re-enrichment
        db.clear_tx_io(transaction_id)

        # Parse outputs
        wallet_output_total = 0.0
        total_output = 0.0
        for vout_entry in tx_data.get("vout", []):
            vout_index = vout_entry.get("n", 0)
            value = vout_entry.get("value", 0.0)
            total_output += value

            # Extract address from scriptPubKey
            spk = vout_entry.get("scriptPubKey", {})
            addr = None
            if "address" in spk:
                addr = spk["address"]
            elif "addresses" in spk and spk["addresses"]:
                addr = spk["addresses"][0]

            db.add_tx_output(transaction_id, vout_index, addr, value)

            if addr and addr in wallet_addresses:
                wallet_output_total += value

        # Parse inputs
        wallet_input_total = 0.0
        total_input = 0.0
        is_coinbase = False

        for vin in tx_data.get("vin", []):
            if "coinbase" in vin:
                is_coinbase = True
                db.add_tx_input(transaction_id, None, None, None, None)
                continue

            prev_txid = vin.get("txid")
            prev_vout = vin.get("vout")
            addr = None
            value = None

            if prev_txid and prev_txid in tx_cache:
                prev_tx = tx_cache[prev_txid]
                prev_outputs = prev_tx.get("vout", [])
                if prev_vout is not None and prev_vout < len(prev_outputs):
                    prev_out = prev_outputs[prev_vout]
                    value = prev_out.get("value", 0.0)
                    total_input += value
                    spk = prev_out.get("scriptPubKey", {})
                    if "address" in spk:
                        addr = spk["address"]
                    elif "addresses" in spk and spk["addresses"]:
                        addr = spk["addresses"][0]

                    if addr and addr in wallet_addresses:
                        wallet_input_total += value

            db.add_tx_input(transaction_id, prev_txid, prev_vout, addr, value)

        # Classify transaction
        if is_coinbase:
            tx_type = "receive"
            amount_btc = wallet_output_total
            fee_btc = 0.0
        elif wallet_input_total > 0:
            tx_type = "send"
            amount_btc = -(wallet_input_total - wallet_output_total)
            fee_btc = total_input - total_output if total_input > 0 else 0.0
        elif wallet_output_total > 0:
            tx_type = "receive"
            amount_btc = wallet_output_total
            fee_btc = total_input - total_output if total_input > 0 else 0.0
        else:
            tx_type = "unknown"
            amount_btc = 0.0
            fee_btc = 0.0

        confirmations = tx_data.get("confirmations", 0)

        db.update_transaction_details(
            transaction_id=transaction_id,
            timestamp=timestamp,
            tx_type=tx_type,
            amount_btc=amount_btc,
            fee_btc=fee_btc,
            confirmations=confirmations,
            raw_data=tx_data,
        )
        enriched_count += 1

    return enriched_count


# ----- UI Routes -----

@app.route("/")
def index():
    """Serve the main web UI."""
    return render_template("index.html")


# ----- API Routes -----

@app.route("/api/health", methods=["GET"])
def health_check():
    """Health check: verify electrs and mempool connectivity."""
    electrs_ok = False
    mempool_ok = False
    electrs_error = None
    mempool_error = None

    try:
        electrs._request("server.version", ["cost-basis", "1.4"])
        electrs_ok = True
    except Exception:
        electrs_error = "Connection failed"

    try:
        mempool_ok = mempool.health_check()
    except Exception:
        mempool_error = "Connection failed"

    status = "healthy" if (electrs_ok and mempool_ok) else "degraded"
    return jsonify({
        "status": status,
        "electrs": {"ok": electrs_ok, "error": electrs_error},
        "mempool": {"ok": mempool_ok, "error": mempool_error},
    }), 200


@app.route("/api/wallets", methods=["GET"])
def list_wallets():
    """List all wallets."""
    wallets = db.list_wallets()
    return jsonify(wallets)


@app.route("/api/wallets", methods=["POST"])
def add_wallet():
    """
    Add a new wallet. Accepts JSON with 'label' and either:
    - Single-sig: 'xpub' field
    - Multisig via BSMS: 'wallet_type': 'multisig', 'bsms_content': '<bsms file content>'
    - Multisig manual: 'wallet_type': 'multisig', 'xpubs': [...], 'required_sigs': M
    """
    data = request.get_json()
    if not data or "label" not in data:
        return jsonify({"error": "Missing 'label'"}), 400

    label = data["label"]
    wallet_type = data.get("wallet_type", "single")

    if wallet_type == "multisig":
        # Check if BSMS content is provided
        bsms_content = data.get("bsms_content")
        if bsms_content:
            try:
                bsms_data = parse_bsms(bsms_content)
                xpubs = bsms_data["xpubs"]
                required_sigs = bsms_data["m"]
                derivation_paths = bsms_data["derivation_paths"]
                script_type = bsms_data["script_type"]
                n = bsms_data["n"]
                m = bsms_data["m"]
            except ValueError as e:
                return jsonify({"error": f"Invalid BSMS file: {str(e)}"}), 400
        else:
            # Manual multisig entry (legacy support)
            xpubs = data.get("xpubs", [])
            required_sigs = data.get("required_sigs")
            derivation_paths = data.get("derivation_paths", [])

            if not xpubs or len(xpubs) < 2:
                return jsonify({"error": "Multisig requires at least 2 xpubs"}), 400

            if required_sigs is None:
                return jsonify({"error": "Missing 'required_sigs' for multisig wallet"}), 400

            # Normalize and pad derivation_paths to match xpubs length
            derivation_paths = [normalize_derivation_path(p) for p in derivation_paths]
            while len(derivation_paths) < len(xpubs):
                derivation_paths.append("")

            n = len(xpubs)
            m = int(required_sigs)

            if m < 1 or m > n:
                return jsonify({"error": f"Invalid M-of-N: {m}-of-{n}. M must be between 1 and N."}), 400

            # Use provided script_type or auto-detect from derivation paths
            script_type = data.get("script_type")
            if not script_type:
                script_type = "p2sh"  # default
                for path in derivation_paths:
                    if path:
                        script_type = parse_script_type_from_path(path)
                        break

        # Create hash from sorted xpubs for deduplication
        sorted_xpubs = sorted(xpubs)
        xpub_hash = hashlib.sha256("|".join(sorted_xpubs).encode()).hexdigest()

        multisig_config = {
            "m": m,
            "n": n,
            "xpubs": xpubs,
            "derivation_paths": derivation_paths,
            "script_type": script_type
        }

        existing = db.get_wallet_by_hash(xpub_hash)
        if existing:
            return jsonify({"error": "Wallet already exists", "wallet": existing}), 409

        wallet_id = db.add_wallet(
            label=label,
            xpub_hash=xpub_hash,
            wallet_type="multisig",
            multisig_config=multisig_config
        )
    else:
        # Single-sig wallet
        xpub = data.get("xpub")
        if not xpub:
            return jsonify({"error": "Missing 'xpub' for single-sig wallet"}), 400

        xpub_hash = hashlib.sha256(xpub.encode()).hexdigest()

        existing = db.get_wallet_by_hash(xpub_hash)
        if existing:
            return jsonify({"error": "Wallet already exists", "wallet": existing}), 409

        wallet_id = db.add_wallet(label=label, xpub_hash=xpub_hash, wallet_type="single",
                                  metadata={"xpub": xpub})

    wallet = db.get_wallet(wallet_id)
    return jsonify(wallet), 201


@app.route("/api/parse-bsms", methods=["POST"])
def parse_bsms_endpoint():
    """
    Parse a BSMS file and return the extracted configuration.
    Useful for previewing before adding a wallet.
    """
    data = request.get_json()
    if not data or "bsms_content" not in data:
        return jsonify({"error": "Missing 'bsms_content'"}), 400

    try:
        result = parse_bsms(data["bsms_content"])
        return jsonify(result)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/wallets/<int:wallet_id>", methods=["DELETE"])
def delete_wallet(wallet_id):
    """Delete a wallet and all associated data."""
    wallet = db.get_wallet(wallet_id)
    if not wallet:
        return jsonify({"error": "Wallet not found"}), 404

    db.delete_wallet(wallet_id)
    return jsonify({"message": "Wallet deleted", "id": wallet_id})


@app.route("/api/wallets/<int:wallet_id>/scan", methods=["POST"])
def scan_wallet(wallet_id):
    """
    Derive addresses from xpub(s), scan via electrs, store results.

    For single-sig wallets: requires 'xpub' in request body
    For multisig wallets: uses stored xpubs from multisig_config, or accepts 'xpubs' override
    """
    wallet = db.get_wallet(wallet_id)
    if not wallet:
        return jsonify({"error": "Wallet not found"}), 404

    data = request.get_json() or {}
    count = data.get("count", 20)
    gap_limit = data.get("gap_limit", DEFAULT_GAP_LIMIT)

    wallet_type = wallet.get("wallet_type", "single")

    # Determine if this is multisig or single-sig
    if wallet_type == "multisig":
        # Get xpubs from stored config or request body
        multisig_config = wallet.get("multisig_config")
        if multisig_config and isinstance(multisig_config, str):
            multisig_config = json.loads(multisig_config)

        xpubs = data.get("xpubs") or (multisig_config.get("xpubs") if multisig_config else None)
        required_sigs = data.get("required_sigs") or (multisig_config.get("m") if multisig_config else None)
        derivation_paths = data.get("derivation_paths") or (multisig_config.get("derivation_paths") if multisig_config else [])
        script_type = data.get("script_type") or (multisig_config.get("script_type") if multisig_config else None)

        if not xpubs or len(xpubs) < 2:
            return jsonify({"error": "Multisig wallet requires xpubs (provide in request or ensure stored config)"}), 400
        if not required_sigs:
            return jsonify({"error": "Multisig wallet requires required_sigs (M value)"}), 400

        # Normalize and pad derivation_paths
        derivation_paths = [normalize_derivation_path(p) for p in derivation_paths]
        while len(derivation_paths) < len(xpubs):
            derivation_paths.append("")

        # Auto-detect script type if not provided
        if not script_type:
            for path in derivation_paths:
                if path:
                    script_type = parse_script_type_from_path(path)
                    break
            if not script_type:
                script_type = "p2sh"

        m = int(required_sigs)
        is_multisig = True
    else:
        # Read xpub from stored metadata (saved at wallet creation)
        wallet_metadata = wallet.get("metadata")
        if wallet_metadata and isinstance(wallet_metadata, str):
            wallet_metadata = json.loads(wallet_metadata)
        xpub = (wallet_metadata.get("xpub") if wallet_metadata else None) or data.get("xpub")
        if not xpub:
            return jsonify({"error": "No xpub found for this wallet. Please delete and re-add it."}), 400
        is_multisig = False
        derivation_paths = []

    total_tx = 0
    used_addresses = 0
    all_txids = set()

    # Determine if we need to derive change level based on derivation paths
    # By default, always derive /change/index (standard BIP32 structure)
    # Only skip change derivation if path has 6+ parts AND ends with unhardened 0/1
    # (indicating xpub was exported at the change level, e.g., m/48'/0'/0'/2'/0)
    needs_change_derivation = True
    if is_multisig and derivation_paths:
        for path in derivation_paths:
            if path:
                path_clean = path.strip().rstrip('/')
                parts = path_clean.split('/')
                # Only skip change derivation if path has 6+ levels
                # (e.g., m/48'/0'/0'/2'/0 = 6 parts, where /0 is the change level)
                # Paths like m/45'/0/0/0 (5 parts) still need /change/index derivation
                if len(parts) >= 6:
                    last_part = parts[-1]
                    is_unhardened = "'" not in last_part and "h" not in last_part.lower()
                    if is_unhardened and last_part in ('0', '1'):
                        needs_change_derivation = False
                        app.logger.debug(f"Path has 6+ levels ending with unhardened {last_part}, skipping change derivation")
                break

    if is_multisig and not needs_change_derivation:
        change_values = (0,)  # xpub already at change level, derive /index only
    else:
        change_values = (0, 1)  # derive /change/index

    for change in change_values:
        if is_multisig:
            app.logger.debug(f"Deriving multisig addresses: m={m}, change={change}, script_type={script_type}, needs_change={needs_change_derivation}")
            addresses = derive_multisig_addresses_with_paths(
                xpubs, m, derivation_paths,
                change=change, count=count,
                include_change_in_path=needs_change_derivation,
                script_type=script_type
            )
            app.logger.debug(f"Derived {len(addresses)} multisig addresses for change={change}")
        else:
            addresses = derive_addresses(xpub, change=change, count=count, gap_limit=gap_limit)

        consecutive_unused = 0
        for idx, addr in enumerate(addresses):
            try:
                history = electrs.get_history(addr)
                balance = electrs.get_balance(addr)
            except Exception as e:
                continue

            is_used = bool(history) or balance["confirmed"] > 0 or balance["unconfirmed"] > 0

            # Store address in database with meaningful derivation path
            if is_multisig and not needs_change_derivation:
                deriv_path = f".../{idx}"  # xpub already includes change level
            else:
                deriv_path = f".../{change}/{idx}"
            db.add_address(wallet_id, addr, deriv_path, change, idx)
            db.update_address_status(addr, is_used, balance["confirmed"], balance["unconfirmed"])

            if is_used:
                consecutive_unused = 0
                used_addresses += 1

                for tx in history:
                    # Handle both dict format and potential string format
                    if isinstance(tx, dict):
                        txid = tx.get("tx_hash")
                        height = tx.get("height", 0)
                    else:
                        # Log unexpected format for debugging
                        app.logger.warning(f"Unexpected history item format: {type(tx)}")
                        continue
                    if txid and txid not in all_txids:
                        all_txids.add(txid)
                        db.add_transaction(
                            wallet_id=wallet_id,
                            txid=txid,
                            block_height=height,
                            timestamp=None,
                            tx_type="unknown",
                            amount_btc=0.0,
                            raw_data=tx,
                        )
                        total_tx += 1
            else:
                consecutive_unused += 1
                if consecutive_unused >= gap_limit:
                    break

    # Enrich transactions with full details from electrs
    enriched_count = enrich_transactions(wallet_id, all_txids, electrs, db)

    db.update_wallet_scan_time(wallet_id)

    return jsonify({
        "wallet_id": wallet_id,
        "wallet_type": wallet_type,
        "used_addresses": used_addresses,
        "transactions_found": total_tx,
        "transactions_enriched": enriched_count,
    })


@app.route("/api/wallets/<int:wallet_id>/transactions", methods=["GET"])
def get_transactions(wallet_id):
    """Get stored transactions for a wallet."""
    wallet = db.get_wallet(wallet_id)
    if not wallet:
        return jsonify({"error": "Wallet not found"}), 404

    transactions = db.get_transactions(wallet_id)
    return jsonify(transactions)


@app.route("/api/wallets/<int:wallet_id>/cost-basis", methods=["POST"])
def compute_cost_basis(wallet_id):
    """Run cost basis matching with price lookups from mempool."""
    wallet = db.get_wallet(wallet_id)
    if not wallet:
        return jsonify({"error": "Wallet not found"}), 404

    data = request.get_json() or {}
    currency = data.get("currency", DEFAULT_CURRENCY)
    method = data.get("method", COST_BASIS_METHOD)

    # Validate method
    if method not in LOT_SELECTORS:
        return jsonify({"error": f"Invalid method. Must be one of: {list(LOT_SELECTORS.keys())}"}), 400

    transactions = db.get_transactions(wallet_id)
    if not transactions:
        return jsonify({"error": "No transactions found. Run /scan first."}), 400

    lots = []
    disposals = []
    lot_id = 0
    disposal_id = 0

    for tx in transactions:
        txid = tx["txid"]
        timestamp = tx.get("timestamp")
        amount_btc = tx.get("amount_btc", 0.0)
        tx_type = tx.get("tx_type", "unknown")

        date_str = ""
        if timestamp:
            date_str = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")

        # Look up historical price
        price_per_btc = 0.0
        if timestamp:
            price_per_btc = price_cache.get_price(timestamp, currency) or 0.0

        fiat_value = abs(amount_btc) * price_per_btc

        if tx_type == "receive" and amount_btc > 0:
            lots.append(Lot(
                id=lot_id,
                txid=txid,
                date=date_str,
                amount_btc=amount_btc,
                cost_basis_fiat=fiat_value,
                currency=currency,
            ))
            lot_id += 1
        elif tx_type == "send" and amount_btc != 0:
            disposals.append(Disposal(
                id=disposal_id,
                txid=txid,
                date=date_str,
                amount_btc=abs(amount_btc),
                proceeds_fiat=fiat_value,
                currency=currency,
            ))
            disposal_id += 1

    if not lots:
        return jsonify({"error": "No receive transactions to compute cost basis from."}), 400

    try:
        events, summary = match_lots(lots, disposals, method=method)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    # Calculate unrealized cost basis (holdings)
    total_acquisition_cost = sum(lot.cost_basis_fiat for lot in lots)
    total_btc_remaining = summary["total_btc_received"] - summary["total_btc_spent"]

    # Get current price for unrealized gain calculation
    current_price = price_cache.client.get_current_price(currency) or 0.0
    current_value = total_btc_remaining * current_price

    # Calculate remaining cost basis after disposals
    # This is the weighted cost basis of unsold lots
    remaining_cost_basis = total_acquisition_cost - summary["total_cost_basis_fiat"]
    unrealized_gain = current_value - remaining_cost_basis

    # Average cost per BTC for remaining holdings
    avg_cost_per_btc = remaining_cost_basis / total_btc_remaining if total_btc_remaining > 0 else 0.0

    summary["holdings"] = {
        "btc_balance": total_btc_remaining,
        "total_acquisition_cost": total_acquisition_cost,
        "remaining_cost_basis": remaining_cost_basis,
        "avg_cost_per_btc": avg_cost_per_btc,
        "current_price": current_price,
        "current_value": current_value,
        "unrealized_gain": unrealized_gain,
    }

    return jsonify({"events": events, "summary": summary})


@app.route("/api/price/<int:timestamp>", methods=["GET"])
def get_price(timestamp):
    """Get historical BTC price at a given unix timestamp."""
    currency = request.args.get("currency", DEFAULT_CURRENCY)
    price = price_cache.get_price(timestamp, currency)
    if price is None:
        return jsonify({"error": "Price not available for this timestamp"}), 404
    return jsonify({"timestamp": timestamp, "currency": currency, "price": price})


@app.route("/api/wallets/<int:wallet_id>/debug-addresses", methods=["GET"])
def debug_addresses(wallet_id):
    """Debug endpoint: show derived addresses for a multisig wallet."""
    wallet = db.get_wallet(wallet_id)
    if not wallet:
        return jsonify({"error": "Wallet not found"}), 404

    if wallet.get("wallet_type") != "multisig":
        return jsonify({"error": "Only multisig wallets supported"}), 400

    multisig_config = wallet.get("multisig_config")
    if multisig_config and isinstance(multisig_config, str):
        multisig_config = json.loads(multisig_config)

    if not multisig_config:
        return jsonify({"error": "No multisig config found"}), 400

    xpubs = multisig_config.get("xpubs", [])
    m = multisig_config.get("m")
    derivation_paths = multisig_config.get("derivation_paths", [])
    script_type = multisig_config.get("script_type", "p2sh")

    # Normalize paths
    derivation_paths = [normalize_derivation_path(p) for p in derivation_paths]

    # Derive first 5 receive addresses
    receive_addresses = derive_multisig_addresses_with_paths(
        xpubs, m, derivation_paths,
        change=0, count=5,
        include_change_in_path=True,
        script_type=script_type
    )

    return jsonify({
        "wallet_id": wallet_id,
        "m_of_n": f"{m}-of-{len(xpubs)}",
        "script_type": script_type,
        "derivation_paths": derivation_paths,
        "xpubs_prefix": [x[:20] + "..." for x in xpubs],
        "first_5_receive_addresses": receive_addresses
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
