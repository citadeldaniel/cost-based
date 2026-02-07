"""Error handling tests for the Flask API.

Tests invalid inputs, missing fields, duplicate wallets, BSMS parsing errors,
non-existent wallet operations, invalid cost basis methods, and edge cases.
"""

import json
import os
import sys
import tempfile
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as app_module
from database import Database


@pytest.fixture
def test_db():
    """Create a fresh temporary SQLite database."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    db = Database(path)
    yield db
    os.unlink(path)


@pytest.fixture
def mock_electrs():
    """Mock electrs that returns empty history/balance."""
    mock = MagicMock()
    mock.get_history.return_value = []
    mock.get_balance.return_value = {"confirmed": 0, "unconfirmed": 0}
    mock.get_transaction.return_value = None
    return mock


@pytest.fixture
def mock_price_cache():
    """Mock price cache that returns a fixed price."""
    mock = MagicMock()
    mock.get_price.return_value = 50000.0
    mock.client.get_current_price.return_value = 100000.0
    return mock


@pytest.fixture
def client(test_db, mock_electrs, mock_price_cache):
    """Flask test client with patched db, electrs, and price_cache."""
    app_module.app.config["TESTING"] = True
    original_db = app_module.db
    original_electrs = app_module.electrs
    original_price_cache = app_module.price_cache
    app_module.db = test_db
    app_module.electrs = mock_electrs
    app_module.price_cache = mock_price_cache
    with app_module.app.test_client() as client:
        yield client
    app_module.db = original_db
    app_module.electrs = original_electrs
    app_module.price_cache = original_price_cache


TEST_XPUB = (
    "zpub6rFR7y4Q2AijBEqTUquhVz398htDFrtymD9xYYfG1m4wAcvPhXNfE3EfH1r1ADqtfSdVCToUG868RvUUkgDKf31mGDtKsAYz2oz2AGutZYs"
)

TEST_XPUB2 = (
    "xpub6CUGRUonZSQ4TWtTMmzXdrXDtypWKiKrhko4egpiMZbpiaQL2jkwSB1icqYh2cfDfVxdx4df189oLKnC5fSwqPfgyP3hooxujYzAu3fDVmz"
)


# ===== Wallet creation error handling =====

class TestAddWalletMissingFields:
    def test_missing_label(self, client):
        resp = client.post("/api/wallets", json={"xpub": TEST_XPUB})
        assert resp.status_code == 400
        assert "label" in resp.get_json()["error"].lower()

    def test_missing_xpub_single_sig(self, client):
        resp = client.post("/api/wallets", json={"label": "Test"})
        assert resp.status_code == 400
        assert "xpub" in resp.get_json()["error"].lower()

    def test_empty_body(self, client):
        resp = client.post("/api/wallets", json={})
        assert resp.status_code == 400

    def test_no_json_body(self, client):
        resp = client.post("/api/wallets", data="not json",
                           content_type="text/plain")
        # Flask returns 415 Unsupported Media Type for non-JSON content
        assert resp.status_code in (400, 415)


class TestAddWalletDuplicate:
    def test_duplicate_single_sig_xpub(self, client):
        resp1 = client.post("/api/wallets", json={"label": "First", "xpub": TEST_XPUB})
        assert resp1.status_code == 201

        resp2 = client.post("/api/wallets", json={"label": "Second", "xpub": TEST_XPUB})
        assert resp2.status_code == 409
        assert "already exists" in resp2.get_json()["error"].lower()

    def test_duplicate_multisig(self, client):
        payload = {
            "label": "Multi1",
            "wallet_type": "multisig",
            "xpubs": [TEST_XPUB, TEST_XPUB2],
            "required_sigs": 2,
            "derivation_paths": ["m/48'/0'/0'/2'", "m/48'/0'/0'/2'"],
        }
        resp1 = client.post("/api/wallets", json=payload)
        assert resp1.status_code == 201

        payload["label"] = "Multi2"
        resp2 = client.post("/api/wallets", json=payload)
        assert resp2.status_code == 409


# ===== Multisig-specific validation =====

class TestMultisigValidation:
    def test_fewer_than_two_xpubs(self, client):
        resp = client.post("/api/wallets", json={
            "label": "Bad Multi",
            "wallet_type": "multisig",
            "xpubs": [TEST_XPUB],
            "required_sigs": 1,
        })
        assert resp.status_code == 400
        assert "at least 2" in resp.get_json()["error"].lower()

    def test_empty_xpubs_list(self, client):
        resp = client.post("/api/wallets", json={
            "label": "Bad Multi",
            "wallet_type": "multisig",
            "xpubs": [],
            "required_sigs": 1,
        })
        assert resp.status_code == 400

    def test_missing_required_sigs(self, client):
        resp = client.post("/api/wallets", json={
            "label": "Bad Multi",
            "wallet_type": "multisig",
            "xpubs": [TEST_XPUB, TEST_XPUB2],
        })
        assert resp.status_code == 400
        assert "required_sigs" in resp.get_json()["error"].lower()

    def test_m_greater_than_n(self, client):
        resp = client.post("/api/wallets", json={
            "label": "Bad Multi",
            "wallet_type": "multisig",
            "xpubs": [TEST_XPUB, TEST_XPUB2],
            "required_sigs": 5,
        })
        assert resp.status_code == 400
        assert "invalid m-of-n" in resp.get_json()["error"].lower()

    def test_m_zero(self, client):
        resp = client.post("/api/wallets", json={
            "label": "Bad Multi",
            "wallet_type": "multisig",
            "xpubs": [TEST_XPUB, TEST_XPUB2],
            "required_sigs": 0,
        })
        assert resp.status_code == 400


# ===== BSMS parsing errors =====

class TestBSMSParsingErrors:
    def test_missing_bsms_content(self, client):
        resp = client.post("/api/parse-bsms", json={})
        assert resp.status_code == 400
        assert "bsms_content" in resp.get_json()["error"].lower()

    def test_invalid_bsms_header(self, client):
        resp = client.post("/api/parse-bsms", json={
            "bsms_content": "NOT_BSMS\nwsh(sortedmulti(2,xpub1,xpub2))"
        })
        assert resp.status_code == 400
        assert "bsms" in resp.get_json()["error"].lower()

    def test_empty_bsms_content(self, client):
        resp = client.post("/api/parse-bsms", json={"bsms_content": ""})
        assert resp.status_code == 400

    def test_bsms_single_line(self, client):
        resp = client.post("/api/parse-bsms", json={"bsms_content": "BSMS 1.0"})
        assert resp.status_code == 400

    def test_bsms_unknown_descriptor(self, client):
        resp = client.post("/api/parse-bsms", json={
            "bsms_content": "BSMS 1.0\npkh(xpub123)"
        })
        assert resp.status_code == 400
        assert "descriptor" in resp.get_json()["error"].lower()

    def test_bsms_invalid_wallet_creation(self, client):
        """Invalid BSMS passed during wallet creation."""
        resp = client.post("/api/wallets", json={
            "label": "Bad BSMS",
            "wallet_type": "multisig",
            "bsms_content": "garbage data",
        })
        assert resp.status_code == 400
        assert "bsms" in resp.get_json()["error"].lower()


# ===== Non-existent wallet operations =====

class TestNonExistentWallet:
    def test_delete_nonexistent(self, client):
        resp = client.delete("/api/wallets/9999")
        assert resp.status_code == 404
        assert "not found" in resp.get_json()["error"].lower()

    def test_scan_nonexistent(self, client):
        resp = client.post("/api/wallets/9999/scan", json={"xpub": TEST_XPUB})
        assert resp.status_code == 404

    def test_get_transactions_nonexistent(self, client):
        resp = client.get("/api/wallets/9999/transactions")
        assert resp.status_code == 404

    def test_cost_basis_nonexistent(self, client):
        resp = client.post("/api/wallets/9999/cost-basis", json={})
        assert resp.status_code == 404


# ===== Cost basis validation =====

class TestCostBasisValidation:
    def test_invalid_method(self, client, test_db):
        # Create a wallet first
        resp = client.post("/api/wallets", json={"label": "Test", "xpub": TEST_XPUB})
        wallet_id = resp.get_json()["id"]

        resp = client.post(f"/api/wallets/{wallet_id}/cost-basis",
                           json={"method": "INVALID_METHOD"})
        assert resp.status_code == 400
        assert "invalid method" in resp.get_json()["error"].lower()

    def test_no_transactions(self, client, test_db):
        """Cost basis fails if wallet has no transactions yet."""
        resp = client.post("/api/wallets", json={"label": "Test", "xpub": TEST_XPUB})
        wallet_id = resp.get_json()["id"]

        resp = client.post(f"/api/wallets/{wallet_id}/cost-basis", json={})
        assert resp.status_code == 400
        assert "no transactions" in resp.get_json()["error"].lower()

    def test_no_receive_transactions(self, client, test_db):
        """Cost basis fails if wallet has only send transactions (no lots)."""
        resp = client.post("/api/wallets", json={"label": "Test", "xpub": TEST_XPUB})
        wallet_id = resp.get_json()["id"]

        # Manually add a send-only transaction
        test_db.add_transaction(wallet_id, "send_tx_001", 800000,
                                timestamp=1700000000, tx_type="send",
                                amount_btc=-0.001)

        resp = client.post(f"/api/wallets/{wallet_id}/cost-basis", json={})
        assert resp.status_code == 400
        assert "no receive" in resp.get_json()["error"].lower()


# ===== Scan endpoint edge cases =====

class TestScanEdgeCases:
    def test_scan_single_sig_no_xpub_anywhere(self, client, test_db):
        """Single-sig wallet with no metadata and no xpub in body → error."""
        import hashlib
        xpub_hash = hashlib.sha256(b"some_xpub").hexdigest()
        wallet_id = test_db.add_wallet("NoMeta", xpub_hash, wallet_type="single")

        resp = client.post(f"/api/wallets/{wallet_id}/scan", json={})
        assert resp.status_code == 400
        assert "no xpub found" in resp.get_json()["error"].lower()

    def test_scan_multisig_missing_xpubs(self, client, test_db):
        """Multisig wallet with empty config and no xpubs in body → error."""
        import hashlib
        xpub_hash = hashlib.sha256(b"multi_xpubs").hexdigest()
        wallet_id = test_db.add_wallet("BadMulti", xpub_hash, wallet_type="multisig")

        resp = client.post(f"/api/wallets/{wallet_id}/scan", json={})
        assert resp.status_code == 400
        assert "xpubs" in resp.get_json()["error"].lower()


# ===== Network failure handling =====

class TestNetworkFailures:
    def test_electrs_failure_during_scan(self, client, test_db, mock_electrs):
        """If electrs raises on get_history, scan continues gracefully."""
        mock_electrs.get_history.side_effect = ConnectionError("electrs unreachable")
        mock_electrs.get_balance.side_effect = ConnectionError("electrs unreachable")

        resp = client.post("/api/wallets", json={"label": "Test", "xpub": TEST_XPUB})
        wallet_id = resp.get_json()["id"]

        # Scan should succeed but find 0 transactions
        resp = client.post(f"/api/wallets/{wallet_id}/scan", json={})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["transactions_found"] == 0
        assert data["used_addresses"] == 0

    def test_health_check_electrs_down(self, client, mock_electrs):
        """Health check reports degraded when electrs is unreachable."""
        mock_electrs._request.side_effect = ConnectionError("electrs down")

        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["electrs"]["ok"] is False
        assert data["electrs"]["error"] == "Connection failed"
        # Must NOT contain internal hostnames or .onion addresses
        assert ".onion" not in (data["electrs"]["error"] or "")
        assert "embassy" not in (data["electrs"]["error"] or "")

    def test_health_check_mempool_down(self, client):
        """Health check reports degraded when mempool is unreachable."""
        with patch.object(app_module, "mempool") as mock_mempool:
            mock_mempool.health_check.side_effect = ConnectionError("mempool down")
            resp = client.get("/api/health")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["mempool"]["ok"] is False


# ===== Debug endpoint validation =====

class TestDebugEndpoint:
    def test_debug_nonexistent_wallet(self, client):
        resp = client.get("/api/wallets/9999/debug-addresses")
        assert resp.status_code == 404

    def test_debug_single_sig_wallet_rejected(self, client):
        resp = client.post("/api/wallets", json={"label": "Test", "xpub": TEST_XPUB})
        wallet_id = resp.get_json()["id"]

        resp = client.get(f"/api/wallets/{wallet_id}/debug-addresses")
        assert resp.status_code == 400
        assert "multisig" in resp.get_json()["error"].lower()
