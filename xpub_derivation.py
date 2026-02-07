"""
Address derivation from xpub for Bitcoin wallets.
Supports BIP44 (P2PKH), BIP49 (P2SH-P2WPKH), BIP84 (P2WPKH/bech32),
and BIP45 P2SH multisig with BIP67 lexicographic key sorting.
"""

import hashlib
import hmac
import re
from typing import List, Tuple, Optional
import bech32


def strip_key_origin(xpub: str) -> Tuple[str, Optional[str]]:
    """
    Strip key origin info from an xpub if present.

    Sparrow/Coldcard export xpubs in descriptor format with key origin:
    [fingerprint/derivation/path]xpub...

    Args:
        xpub: Extended public key, possibly with key origin prefix

    Returns:
        Tuple of (clean_xpub, key_origin) where key_origin is None if not present
    """
    xpub = xpub.strip()

    # Match key origin pattern: [fingerprint/path]
    match = re.match(r'\[([^\]]+)\](.+)', xpub)
    if match:
        key_origin = match.group(1)
        clean_xpub = match.group(2)
        return clean_xpub, key_origin

    return xpub, None


def normalize_derivation_path(path: str) -> str:
    """
    Normalize a derivation path, extracting it from key origin format if needed.

    Handles formats like:
    - "m/48'/0'/0'/2'" -> "m/48'/0'/0'/2'"
    - "[fingerprint/48'/0'/0'/2']" -> "m/48'/0'/0'/2'"
    - "48'/0'/0'/2'" -> "m/48'/0'/0'/2'"

    Args:
        path: Derivation path string, possibly in key origin format

    Returns:
        Normalized derivation path starting with "m/", or empty string if path is empty
    """
    if not path:
        return ""

    path = path.strip()
    if not path:
        return ""

    # Extract path from key origin format [fingerprint/path]
    match = re.match(r'\[([^\]]+)\]', path)
    if match:
        origin = match.group(1)
        # The origin contains fingerprint/path, extract the path portion
        # Format: "fingerprint/48'/0'/0'/2'" -> we want "48'/0'/0'/2'"
        parts = origin.split('/', 1)
        if len(parts) > 1:
            path = parts[1]  # Everything after fingerprint
        else:
            return ""

    # Ensure path starts with "m/"
    if not path.startswith('m/') and not path.startswith('M/'):
        path = 'm/' + path

    return path


def decode_xpub(xpub: str) -> Tuple[bytes, bytes, int]:
    """
    Decode an extended public key.
    Handles key origin prefixes from Sparrow/Coldcard: [fingerprint/path]xpub...
    Returns: (chain_code, public_key, depth)
    """
    # Strip key origin info if present (Sparrow/Coldcard format)
    xpub, _ = strip_key_origin(xpub)

    # Bitcoin base58 alphabet
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

    # Decode base58
    decoded = 0
    for char in xpub:
        decoded = decoded * 58 + alphabet.index(char)
    
    # Convert to bytes (82 bytes: 78 payload + 4 checksum)
    byte_len = (decoded.bit_length() + 7) // 8
    decoded_bytes = decoded.to_bytes(byte_len, byteorder='big').rjust(82, b'\x00')
    
    # Verify checksum (82 bytes = 78 payload + 4 checksum)
    payload = decoded_bytes[:78]
    checksum = decoded_bytes[78:]
    hash_check = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]

    if checksum != hash_check:
        raise ValueError("Invalid xpub checksum")

    # Parse components
    # version = payload[0:4]
    depth = payload[4]
    # parent_fingerprint = payload[5:9]
    # child_number = payload[9:13]
    chain_code = payload[13:45]
    public_key = payload[45:78]
    
    return chain_code, public_key, depth


def derive_child_pubkey(parent_pubkey: bytes, parent_chaincode: bytes, index: int) -> Tuple[bytes, bytes]:
    """
    Derive a child public key using BIP32 public derivation (non-hardened).
    """
    if index >= 0x80000000:
        raise ValueError("Cannot derive hardened child from public key")
    
    # Serialize the index
    index_bytes = index.to_bytes(4, byteorder='big')
    
    # HMAC-SHA512(chain_code, parent_pubkey || index)
    data = parent_pubkey + index_bytes
    hmac_result = hmac.new(parent_chaincode, data, hashlib.sha512).digest()
    
    # Split into left (IL) and right (IR)
    il = hmac_result[:32]
    ir = hmac_result[32:]
    
    # Parse IL as integer
    il_int = int.from_bytes(il, byteorder='big')
    
    # Point addition (simplified for compressed public keys)
    # For production, use a proper secp256k1 library
    # This is a placeholder - you'll need ecdsa or coincurve library
    try:
        from coincurve import PublicKey
        parent_point = PublicKey(parent_pubkey)
        child_point = parent_point.add(il)
        child_pubkey = child_point.format()
    except ImportError:
        # Fallback: would need proper elliptic curve math
        raise ImportError("Install 'coincurve' for proper key derivation: pip install coincurve")
    
    child_chaincode = ir
    
    return child_pubkey, child_chaincode


def derive_address_path(xpub: str, change: int, index: int, address_type: str = "bech32") -> str:
    """
    Derive a single address from xpub.
    
    Args:
        xpub: Extended public key (xpub, ypub, or zpub)
        change: 0 for receiving, 1 for change
        index: Address index
        address_type: "bech32" (native segwit), "p2sh-segwit", or "legacy"
    
    Returns:
        Bitcoin address
    """
    chain_code, public_key, depth = decode_xpub(xpub)
    
    # Derive m/change
    change_pubkey, change_chaincode = derive_child_pubkey(public_key, chain_code, change)
    
    # Derive m/change/index
    address_pubkey, _ = derive_child_pubkey(change_pubkey, change_chaincode, index)
    
    # Generate address based on type
    if address_type == "bech32":
        return pubkey_to_bech32(address_pubkey)
    elif address_type == "p2sh-segwit":
        return pubkey_to_p2sh_segwit(address_pubkey)
    else:  # legacy
        return pubkey_to_legacy(address_pubkey)


def pubkey_to_bech32(pubkey: bytes, hrp: str = "bc") -> str:
    """Convert public key to native segwit (bech32) address."""
    # Hash160 = RIPEMD160(SHA256(pubkey))
    sha = hashlib.sha256(pubkey).digest()
    ripemd = hashlib.new('ripemd160', sha).digest()
    
    # Convert to 5-bit groups for bech32
    witness_program = bech32.convertbits(ripemd, 8, 5)
    
    # Encode with witness version 0
    address = bech32.bech32_encode(hrp, [0] + witness_program)
    
    return address


def pubkey_to_p2sh_segwit(pubkey: bytes) -> str:
    """Convert public key to P2SH-wrapped segwit address."""
    # Hash160 of pubkey
    sha = hashlib.sha256(pubkey).digest()
    pubkey_hash = hashlib.new('ripemd160', sha).digest()
    
    # Witness program: OP_0 <20-byte-hash>
    witness_script = b'\x00\x14' + pubkey_hash
    
    # Hash160 of witness script
    script_hash = hashlib.new('ripemd160', hashlib.sha256(witness_script).digest()).digest()
    
    # Add version byte (0x05 for P2SH mainnet)
    versioned = b'\x05' + script_hash
    
    # Add checksum
    checksum = hashlib.sha256(hashlib.sha256(versioned).digest()).digest()[:4]
    
    # Base58 encode
    return base58_encode(versioned + checksum)


def pubkey_to_legacy(pubkey: bytes) -> str:
    """Convert public key to legacy P2PKH address."""
    # Hash160 of pubkey
    sha = hashlib.sha256(pubkey).digest()
    pubkey_hash = hashlib.new('ripemd160', sha).digest()
    
    # Add version byte (0x00 for P2PKH mainnet)
    versioned = b'\x00' + pubkey_hash
    
    # Add checksum
    checksum = hashlib.sha256(hashlib.sha256(versioned).digest()).digest()[:4]
    
    # Base58 encode
    return base58_encode(versioned + checksum)


def base58_encode(data: bytes) -> str:
    """Encode bytes to base58."""
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    
    # Convert to integer
    num = int.from_bytes(data, byteorder='big')
    
    # Encode
    encoded = ""
    while num > 0:
        num, remainder = divmod(num, 58)
        encoded = alphabet[remainder] + encoded
    
    # Add leading '1's for leading zero bytes
    for byte in data:
        if byte == 0:
            encoded = '1' + encoded
        else:
            break
    
    return encoded


def derive_addresses(xpub: str, change: int = 0, count: int = 20, gap_limit: int = 20) -> List[str]:
    """
    Derive multiple addresses from an xpub.
    
    Args:
        xpub: Extended public key
        change: 0 for receiving, 1 for change addresses
        count: Number of addresses to derive
        gap_limit: Stop after this many unused addresses
    
    Returns:
        List of derived addresses
    """
    # Detect address type from xpub prefix
    # zpub is always bech32, ypub is always p2sh-segwit
    # xpub is ambiguous — default to bech32 (BIP84) as most modern wallets use it
    if xpub.startswith("ypub"):
        address_type = "p2sh-segwit"
    elif xpub.startswith("zpub"):
        address_type = "bech32"
    else:
        address_type = "bech32"
    
    addresses = []
    for i in range(count):
        try:
            addr = derive_address_path(xpub, change, i, address_type)
            addresses.append(addr)
        except Exception as e:
            print(f"Warning: Failed to derive address at index {i}")
            break
    
    return addresses


def derive_pubkey_at_path(xpub: str, change: int, index: int) -> bytes:
    """
    Derive the compressed public key at path m/change/index from an xpub.

    Args:
        xpub: Extended public key
        change: 0 for receiving, 1 for change
        index: Address index

    Returns:
        33-byte compressed public key
    """
    chain_code, public_key, depth = decode_xpub(xpub)

    # Derive m/change
    change_pubkey, change_chaincode = derive_child_pubkey(public_key, chain_code, change)

    # Derive m/change/index
    address_pubkey, _ = derive_child_pubkey(change_pubkey, change_chaincode, index)

    return address_pubkey


def build_multisig_redeem_script(pubkeys: List[bytes], m: int) -> bytes:
    """
    Build an M-of-N multisig redeem script.

    Args:
        pubkeys: List of compressed public keys (must already be sorted lexicographically)
        m: Number of required signatures

    Returns:
        Redeem script bytes
    """
    n = len(pubkeys)

    if m < 1 or m > n:
        raise ValueError(f"Invalid M-of-N: {m}-of-{n}")
    if n > 15:
        raise ValueError("Maximum 15 pubkeys allowed in multisig")

    # OP_M (OP_1 = 0x51, OP_2 = 0x52, ..., OP_16 = 0x60)
    op_m = bytes([0x50 + m])

    # <pubkey1> <pubkey2> ... <pubkeyN>
    # Each pubkey is preceded by its length (0x21 = 33 for compressed)
    pubkey_data = b''
    for pk in pubkeys:
        if len(pk) != 33:
            raise ValueError(f"Expected 33-byte compressed pubkey, got {len(pk)}")
        pubkey_data += bytes([len(pk)]) + pk

    # OP_N
    op_n = bytes([0x50 + n])

    # OP_CHECKMULTISIG = 0xae
    op_checkmultisig = b'\xae'

    return op_m + pubkey_data + op_n + op_checkmultisig


def redeem_script_to_p2sh_address(redeem_script: bytes, mainnet: bool = True) -> str:
    """
    Convert a redeem script to a P2SH address.

    Args:
        redeem_script: The redeem script bytes
        mainnet: True for mainnet (3... prefix), False for testnet (2... prefix)

    Returns:
        P2SH address string
    """
    # SHA256(redeem_script)
    sha256_hash = hashlib.sha256(redeem_script).digest()

    # RIPEMD160(SHA256(redeem_script))
    script_hash = hashlib.new('ripemd160', sha256_hash).digest()

    # Version byte: 0x05 for mainnet P2SH, 0xc4 for testnet P2SH
    version = b'\x05' if mainnet else b'\xc4'

    # Version + script_hash
    versioned = version + script_hash

    # Checksum = first 4 bytes of double SHA256
    checksum = hashlib.sha256(hashlib.sha256(versioned).digest()).digest()[:4]

    # Base58 encode
    return base58_encode(versioned + checksum)


def witness_script_to_p2wsh_address(witness_script: bytes, mainnet: bool = True) -> str:
    """
    Convert a witness script to a P2WSH (native segwit) address.

    Args:
        witness_script: The witness script bytes (same format as redeem script for multisig)
        mainnet: True for mainnet (bc1...), False for testnet (tb1...)

    Returns:
        P2WSH bech32 address string (bc1q... for mainnet)
    """
    # SHA256(witness_script) - note: P2WSH uses SHA256 only, not RIPEMD160
    script_hash = hashlib.sha256(witness_script).digest()

    # Convert 32-byte hash to 5-bit groups for bech32
    witness_program = bech32.convertbits(script_hash, 8, 5)

    # Human-readable part
    hrp = "bc" if mainnet else "tb"

    # Encode with witness version 0
    address = bech32.bech32_encode(hrp, [0] + witness_program)

    return address


def derive_pubkey_direct(xpub: str, index: int) -> bytes:
    """
    Derive the compressed public key at path m/index from an xpub (no change level).

    Args:
        xpub: Extended public key
        index: Address index

    Returns:
        33-byte compressed public key
    """
    chain_code, public_key, depth = decode_xpub(xpub)

    # Derive m/index directly
    address_pubkey, _ = derive_child_pubkey(public_key, chain_code, index)

    return address_pubkey


def derive_multisig_address(xpubs: List[str], m: int, change: int, index: int,
                            mainnet: bool = True, derivation_type: str = "standard",
                            script_type: str = "p2sh") -> Tuple[str, bytes]:
    """
    Derive a single multisig address from multiple xpubs.

    BIP45 specifies the derivation path structure for multisig.
    BIP67 requires lexicographic sorting of public keys.

    Args:
        xpubs: List of extended public keys
        m: Number of required signatures
        change: 0 for receiving, 1 for change
        index: Address index
        mainnet: True for mainnet, False for testnet
        derivation_type: "standard" for /change/index, "direct" for /index only
        script_type: "p2sh" (legacy 3...), "p2wsh" (native segwit bc1q...),
                     or "p2sh-p2wsh" (wrapped segwit 3...)

    Returns:
        Tuple of (address, witness_script/redeem_script)
    """
    n = len(xpubs)

    if n < 2:
        raise ValueError("Multisig requires at least 2 xpubs")
    if m < 1 or m > n:
        raise ValueError(f"Invalid M-of-N: {m}-of-{n}")

    # Derive child pubkey from each xpub at the same path
    pubkeys = []
    for xpub in xpubs:
        if derivation_type == "direct":
            # Direct: derive just /index (no change level)
            pk = derive_pubkey_direct(xpub, index)
        else:
            # Standard: derive /change/index
            pk = derive_pubkey_at_path(xpub, change, index)
        pubkeys.append(pk)

    # BIP67: Sort pubkeys lexicographically (by bytes)
    sorted_pubkeys = sorted(pubkeys)

    # Build the multisig script (witness script for segwit, redeem script for legacy)
    multisig_script = build_multisig_redeem_script(sorted_pubkeys, m)

    # Generate address based on script type
    if script_type == "p2wsh":
        # Native segwit (bc1q...)
        address = witness_script_to_p2wsh_address(multisig_script, mainnet)
    elif script_type == "p2sh-p2wsh":
        # Wrapped segwit - P2SH wrapping P2WSH
        # The witness script hash becomes the redeem script
        witness_script_hash = hashlib.sha256(multisig_script).digest()
        # Redeem script: OP_0 <32-byte-hash>
        redeem_script = b'\x00\x20' + witness_script_hash
        address = redeem_script_to_p2sh_address(redeem_script, mainnet)
    else:
        # Legacy P2SH (3...)
        address = redeem_script_to_p2sh_address(multisig_script, mainnet)

    return address, multisig_script


def derive_multisig_addresses(xpubs: List[str], m: int, change: int = 0,
                               count: int = 20, mainnet: bool = True,
                               derivation_type: str = "standard",
                               script_type: str = "p2sh") -> List[str]:
    """
    Derive multiple multisig addresses from multiple xpubs.

    Args:
        xpubs: List of extended public keys
        m: Number of required signatures
        change: 0 for receiving, 1 for change addresses (ignored if derivation_type="direct")
        count: Number of addresses to derive
        mainnet: True for mainnet, False for testnet
        derivation_type: "standard" for /change/index, "direct" for /index only
        script_type: "p2sh" (legacy), "p2wsh" (native segwit), "p2sh-p2wsh" (wrapped)

    Returns:
        List of derived addresses
    """
    n = len(xpubs)

    if n < 2:
        raise ValueError("Multisig requires at least 2 xpubs")
    if m < 1 or m > n:
        raise ValueError(f"Invalid M-of-N: {m}-of-{n}")

    addresses = []
    for i in range(count):
        try:
            addr, _ = derive_multisig_address(xpubs, m, change, i, mainnet, derivation_type, script_type)
            addresses.append(addr)
        except Exception as e:
            print(f"Warning: Failed to derive multisig address at index {i}")
            break

    return addresses


def parse_script_type_from_path(path: str) -> str:
    """
    Parse the script type from a BIP48 derivation path.

    BIP48 uses the 4th level to indicate script type:
    - m/48'/coin'/account'/0' = P2SH (legacy)
    - m/48'/coin'/account'/1' = P2SH-P2WSH (wrapped segwit)
    - m/48'/coin'/account'/2' = P2WSH (native segwit)

    Args:
        path: Derivation path string (e.g., "m/48'/0'/0'/2'")

    Returns:
        Script type: "p2sh", "p2sh-p2wsh", or "p2wsh"
    """
    if not path:
        return "p2sh"  # default to legacy

    path_clean = path.strip().lower().replace("h", "'")
    parts = path_clean.split("/")

    # Check if this is a BIP48 path (m/48'/...)
    if len(parts) >= 5 and parts[1] == "48'":
        script_indicator = parts[4].replace("'", "")
        if script_indicator == "0":
            return "p2sh"
        elif script_indicator == "1":
            return "p2sh-p2wsh"
        elif script_indicator == "2":
            return "p2wsh"

    # Default to p2sh for BIP45 or unknown paths
    return "p2sh"


def derive_multisig_addresses_with_paths(xpubs: List[str], m: int,
                                          derivation_paths: List[str],
                                          change: int = 0, count: int = 20,
                                          mainnet: bool = True,
                                          include_change_in_path: bool = True,
                                          script_type: str = None) -> List[str]:
    """
    Derive multiple multisig addresses from xpubs with derivation path awareness.

    This function uses the provided derivation paths to understand where each xpub
    is in the derivation hierarchy. Supports both BIP45 (m/45'/...) and BIP48 (m/48'/...)
    style paths.

    Args:
        xpubs: List of extended public keys
        m: Number of required signatures
        derivation_paths: List of derivation paths (e.g., ["m/45'/0'/0'", "m/48'/0'/0'/2'"])
        change: 0 for receiving, 1 for change addresses
        count: Number of addresses to derive
        mainnet: True for mainnet, False for testnet
        include_change_in_path: If True, derive /change/index; if False, derive /index only
        script_type: Override script type ("p2sh", "p2wsh", "p2sh-p2wsh") or None to auto-detect

    Returns:
        List of derived addresses
    """
    n = len(xpubs)

    if n < 2:
        raise ValueError("Multisig requires at least 2 xpubs")
    if m < 1 or m > n:
        raise ValueError(f"Invalid M-of-N: {m}-of-{n}")

    # Auto-detect script type from paths if not specified
    if script_type is None:
        for path in derivation_paths:
            if path:
                script_type = parse_script_type_from_path(path)
                break
        if script_type is None:
            script_type = "p2sh"

    # Determine derivation type based on include_change_in_path
    derivation_type = "standard" if include_change_in_path else "direct"

    addresses = []
    for i in range(count):
        try:
            addr, _ = derive_multisig_address(xpubs, m, change, i, mainnet, derivation_type, script_type)
            addresses.append(addr)
        except Exception as e:
            print(f"Warning: Failed to derive multisig address at index {i}")
            break

    return addresses


if __name__ == "__main__":
    # Test with a sample xpub (this is a public test key, not real funds)
    test_xpub = "xpub6CUGRUonZSQ4TWtTMmzXdrXDtypWKiKrhko4egpiMZbpiaQL2jkwSB1icqYh2cfDfVxdx4df189oLKnC5fSwqPfgyP3hooxujYzAu3fDVmz"

    print("Deriving 5 addresses from test xpub:")
    addresses = derive_addresses(test_xpub, change=0, count=5)
    for i, addr in enumerate(addresses):
        print(f"  m/0/{i}: {addr}")
