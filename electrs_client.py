"""
Electrs integration for querying Bitcoin transaction history.
"""

import hashlib
import json
import socket
import struct
from typing import List, Dict, Any, Optional
import bech32


def _socks5_connect(proxy_host: str, proxy_port: int, dest_host: str, dest_port: int,
                    timeout: float = 10.0) -> socket.socket:
    """
    Open a TCP connection through a SOCKS5 proxy (e.g. Tor).

    Implements the SOCKS5 CONNECT handshake (RFC 1928) with no-auth
    and domain-name address type, using only stdlib socket.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    sock.connect((proxy_host, proxy_port))

    # Greeting: version=5, 1 auth method (0x00 = no auth)
    sock.sendall(b"\x05\x01\x00")
    resp = sock.recv(2)
    if resp != b"\x05\x00":
        sock.close()
        raise RuntimeError(f"SOCKS5 proxy rejected auth method (got {resp!r})")

    # CONNECT request: version=5, cmd=1 (connect), rsv=0, atyp=3 (domain)
    host_bytes = dest_host.encode("ascii")
    req = b"\x05\x01\x00\x03" + bytes([len(host_bytes)]) + host_bytes + struct.pack("!H", dest_port)
    sock.sendall(req)

    # Read reply header (4 bytes: ver, rep, rsv, atyp)
    reply = sock.recv(4)
    if len(reply) < 4 or reply[1] != 0x00:
        sock.close()
        raise RuntimeError(f"SOCKS5 CONNECT failed (reply byte: {reply[1]:#x})" if len(reply) >= 2
                           else "SOCKS5 CONNECT failed (short reply)")

    # Drain the bound-address field so the socket is ready for application data
    atyp = reply[3]
    if atyp == 0x01:       # IPv4
        sock.recv(4 + 2)
    elif atyp == 0x03:     # Domain
        dlen = sock.recv(1)
        sock.recv(dlen[0] + 2)
    elif atyp == 0x04:     # IPv6
        sock.recv(16 + 2)

    return sock


class ElectrsClient:
    """Client for communicating with electrs via Electrum JSON-RPC protocol."""

    def __init__(self, host: str, port: int = 50001, timeout: float = 10.0,
                 tor_proxy_host: str = "127.0.0.1", tor_proxy_port: int = 9050):
        """
        Initialize electrs client.

        Args:
            host: Electrs host (can be .onion address)
            port: Electrs port (default 50001 for TCP)
            timeout: Socket timeout in seconds
            tor_proxy_host: SOCKS5 proxy host for Tor (default 127.0.0.1)
            tor_proxy_port: SOCKS5 proxy port for Tor (default 9050)
        """
        self.host = host
        self.port = port
        self.timeout = timeout
        self.use_tor = host.endswith(".onion")
        self.tor_proxy_host = tor_proxy_host
        self.tor_proxy_port = tor_proxy_port
        self._sock = None
        self._req_id = 0
        self._recv_buffer = b""

    def connect(self):
        """Open a persistent TCP connection to electrs (through Tor if needed)."""
        self.close()
        if self.use_tor:
            sock = _socks5_connect(self.tor_proxy_host, self.tor_proxy_port,
                                   self.host, self.port, self.timeout)
        else:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(self.timeout)
            sock.connect((self.host, self.port))
        sock.settimeout(self.timeout)
        self._sock = sock

    def close(self):
        """Close the persistent connection if open."""
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def _recv_response(self, expected_id: int) -> bytes:
        """Read from socket and return the response line matching expected_id."""
        # First check if we already have the response buffered
        while b"\n" in self._recv_buffer:
            line, self._recv_buffer = self._recv_buffer.split(b"\n", 1)
            if line:
                try:
                    parsed = json.loads(line.decode("utf-8"))
                    if parsed.get("id") == expected_id:
                        return line
                except (json.JSONDecodeError, UnicodeDecodeError):
                    pass

        # Need to read more data
        while True:
            try:
                chunk = self._sock.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            self._recv_buffer += chunk

            # Check for complete lines
            while b"\n" in self._recv_buffer:
                line, self._recv_buffer = self._recv_buffer.split(b"\n", 1)
                if line:
                    try:
                        parsed = json.loads(line.decode("utf-8"))
                        if parsed.get("id") == expected_id:
                            return line
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        pass

        return b""

    def _request(self, method: str, params: List[Any]) -> Dict[str, Any]:
        """
        Make a JSON-RPC request to electrs over a persistent connection.

        Auto-connects on first use and retries once on connection failure.

        Args:
            method: RPC method name
            params: List of parameters

        Returns:
            JSON response dict
        """
        self._req_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params,
        }
        raw = (json.dumps(payload) + "\n").encode("utf-8")

        expected_id = self._req_id

        for attempt in range(2):
            if self._sock is None:
                self.connect()
                self._recv_buffer = b""  # Clear buffer on new connection
            try:
                self._sock.sendall(raw)
                response_line = self._recv_response(expected_id)
            except (OSError, socket.error):
                self.close()
                if attempt == 0:
                    continue
                raise
            break

        if not response_line:
            self.close()
            raise RuntimeError(f"No response for request ID {expected_id}")

        response = json.loads(response_line.decode("utf-8"))

        # Check for JSON-RPC error
        if "error" in response and response["error"]:
            raise RuntimeError(f"Electrs error: {response['error']}")

        return response
    
    @staticmethod
    def address_to_scripthash(address: str) -> str:
        """
        Convert a Bitcoin address to scripthash for electrs queries.
        
        Args:
            address: Bitcoin address (bech32, P2SH, or legacy)
            
        Returns:
            Scripthash in hex (reversed SHA256 of scriptPubKey)
        """
        # Try bech32 first (native segwit)
        try:
            hrp, data = bech32.bech32_decode(address)
            if hrp in ("bc", "tb", "bcrt") and data:
                decoded = bech32.convertbits(data[1:], 5, 8, False)
                if decoded and len(decoded) in (20, 32):  # P2WPKH or P2WSH
                    witness_version = data[0]
                    witness_program = bytes(decoded)
                    script_pubkey = bytes([witness_version << 4]) + bytes([len(witness_program)]) + witness_program
                    
                    # Actually for witness v0, the script is: OP_0 <length> <hash>
                    script_pubkey = b"\x00" + bytes([len(witness_program)]) + witness_program
                    
                    sha = hashlib.sha256(script_pubkey).digest()
                    return sha[::-1].hex()
        except Exception:
            pass
        
        # P2PKH (legacy, starts with '1') or P2SH (starts with '3')
        raw = ElectrsClient._base58_decode(address)
        if raw is None:
            raise ValueError(f"Unsupported address type: {address}")

        version = raw[0]
        pubkey_hash = raw[1:21]

        if version == 0x00:
            # P2PKH: OP_DUP OP_HASH160 <20> <hash> OP_EQUALVERIFY OP_CHECKSIG
            script_pubkey = b"\x76\xa9\x14" + pubkey_hash + b"\x88\xac"
        elif version == 0x05:
            # P2SH: OP_HASH160 <20> <hash> OP_EQUAL
            script_pubkey = b"\xa9\x14" + pubkey_hash + b"\x87"
        else:
            raise ValueError(f"Unknown Base58Check version byte: {version:#x}")

        sha = hashlib.sha256(script_pubkey).digest()
        return sha[::-1].hex()

    @staticmethod
    def _base58_decode(address: str) -> bytes:
        """
        Base58Check decode a Bitcoin address.

        Returns the payload (version + hash, 21 bytes) or None on failure.
        """
        alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
        n = 0
        for ch in address:
            idx = alphabet.find(ch)
            if idx < 0:
                return None
            n = n * 58 + idx

        raw = n.to_bytes(25, byteorder="big")

        # Verify checksum: last 4 bytes == first 4 bytes of double-SHA256 of payload
        payload, checksum = raw[:21], raw[21:]
        check = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
        if check != checksum:
            return None

        return payload
    
    def get_history(self, address: str) -> List[Dict[str, Any]]:
        """
        Get transaction history for an address.

        Args:
            address: Bitcoin address

        Returns:
            List of transaction dicts with keys: height, tx_hash
        """
        scripthash = self.address_to_scripthash(address)
        response = self._request("blockchain.scripthash.get_history", [scripthash])
        return response.get("result", [])
    
    def get_balance(self, address: str) -> Dict[str, int]:
        """
        Get balance for an address.
        
        Args:
            address: Bitcoin address
            
        Returns:
            Dict with keys: confirmed, unconfirmed (in satoshis)
        """
        scripthash = self.address_to_scripthash(address)
        response = self._request("blockchain.scripthash.get_balance", [scripthash])
        result = response.get("result", {})
        return {
            "confirmed": result.get("confirmed", 0),
            "unconfirmed": result.get("unconfirmed", 0)
        }
    
    def get_transaction(self, txid: str, verbose: bool = True) -> Dict[str, Any]:
        """
        Get raw transaction data.
        
        Args:
            txid: Transaction ID
            verbose: If True, returns decoded transaction
            
        Returns:
            Transaction data
        """
        response = self._request("blockchain.transaction.get", [txid, verbose])
        return response.get("result", {})
    
    def scan_addresses(self, addresses: List[str], gap_limit: int = 20) -> Dict[str, Any]:
        """
        Scan multiple addresses for transactions.
        
        Args:
            addresses: List of Bitcoin addresses
            gap_limit: Stop after this many consecutive unused addresses
            
        Returns:
            Dict with used addresses and their transaction history
        """
        results = {
            "used_addresses": [],
            "all_transactions": {},
            "total_received": 0,
            "total_sent": 0,
            "final_balance": 0
        }
        
        consecutive_unused = 0
        
        for addr in addresses:
            try:
                history = self.get_history(addr)
                balance = self.get_balance(addr)
                
                if history or balance["confirmed"] > 0 or balance["unconfirmed"] > 0:
                    # Address has been used
                    consecutive_unused = 0
                    results["used_addresses"].append({
                        "address": addr,
                        "tx_count": len(history),
                        "balance_confirmed": balance["confirmed"],
                        "balance_unconfirmed": balance["unconfirmed"],
                        "transactions": history
                    })
                    
                    # Aggregate totals
                    results["final_balance"] += balance["confirmed"]
                    
                    # Store unique transactions
                    for tx in history:
                        txid = tx.get("tx_hash")
                        if txid and txid not in results["all_transactions"]:
                            results["all_transactions"][txid] = tx
                else:
                    # Unused address
                    consecutive_unused += 1
                    if consecutive_unused >= gap_limit:
                        break
                        
            except Exception as e:
                print("Warning: Failed to scan an address, skipping")
                continue
        
        return results


def create_electrs_client_from_config(config: Optional[Dict[str, Any]] = None) -> ElectrsClient:
    """
    Create an ElectrsClient from configuration.

    Args:
        config: Configuration dict with keys: host, port, timeout, tor_proxy_host, tor_proxy_port
                If None, uses default Start9 configuration

    Returns:
        ElectrsClient instance
    """
    if config is None:
        config = {
            "host": "electrs.embassy",
            "port": 50001,
            "timeout": 30.0,
        }

    return ElectrsClient(
        host=config.get("host"),
        port=config.get("port", 50001),
        timeout=config.get("timeout", 30.0),
        tor_proxy_host=config.get("tor_proxy_host", "127.0.0.1"),
        tor_proxy_port=config.get("tor_proxy_port", 9050),
    )


if __name__ == "__main__":
    # Test with a known address
    client = ElectrsClient(
        host="your-electrs-host.onion",
        port=50001,
    )

    test_address = "bc1qjh4xdrsry27enkk9fl7ujzyadrjkcw4p2uy76c"
    
    print(f"Testing with address: {test_address}")
    print(f"Scripthash: {client.address_to_scripthash(test_address)}")
    
    try:
        history = client.get_history(test_address)
        print(f"Transaction history ({len(history)} txs):")
        for tx in history[:5]:  # Show first 5
            print(f"  - {tx}")
    except Exception as e:
        print(f"Error: {e}")
