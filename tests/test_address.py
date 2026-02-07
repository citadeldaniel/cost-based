"""Address derivation and scripthash tests."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from xpub_derivation import derive_addresses, derive_address_path, strip_key_origin, decode_xpub, normalize_derivation_path
from electrs_client import ElectrsClient


class TestBech32Derivation:
    def test_first_five_receiving_addresses(self, fixture_data):
        xpub = fixture_data["xpub"]
        addresses = derive_addresses(xpub, change=0, count=5)
        expected = fixture_data["receiving_addresses"]
        assert addresses == expected


class TestChangeDerviation:
    def test_first_five_change_addresses(self, fixture_data):
        xpub = fixture_data["xpub"]
        addresses = derive_addresses(xpub, change=1, count=5)
        expected = fixture_data["change_addresses"]
        assert addresses == expected


class TestBech32Scripthash:
    def test_known_address(self):
        addr = "bc1qjh4xdrsry27enkk9fl7ujzyadrjkcw4p2uy76c"
        scripthash = ElectrsClient.address_to_scripthash(addr)
        # scripthash should be a 64-char hex string (32 bytes reversed sha256)
        assert len(scripthash) == 64
        assert all(c in "0123456789abcdef" for c in scripthash)


class TestP2PKHScripthash:
    def test_legacy_address(self):
        addr = "1M2hwD5XKoYhgvfqxxe6KMxuNQQm3736kU"
        scripthash = ElectrsClient.address_to_scripthash(addr)
        assert len(scripthash) == 64
        assert all(c in "0123456789abcdef" for c in scripthash)


class TestP2SHScripthash:
    def test_p2sh_address(self):
        addr = "3AZTUjRv5513hERvR4Scap7crTYBFQ2TkG"
        scripthash = ElectrsClient.address_to_scripthash(addr)
        assert len(scripthash) == 64
        assert all(c in "0123456789abcdef" for c in scripthash)


class TestInvalidAddress:
    def test_raises_value_error(self):
        with pytest.raises((ValueError, Exception)):
            ElectrsClient.address_to_scripthash("invalidaddress12345")


class TestYpubDetection:
    def test_ypub_selects_p2sh_segwit(self):
        """Verify ypub prefix triggers p2sh-segwit address type selection."""
        # We can't derive from a fake ypub without valid key data,
        # but we can test the prefix detection logic in derive_addresses.
        from xpub_derivation import derive_addresses as _da
        import xpub_derivation

        # Patch decode_xpub and derive_child_pubkey to capture address_type
        captured = {}
        original_derive = xpub_derivation.derive_address_path

        def patched_derive(xpub, change, index, address_type="bech32"):
            captured["address_type"] = address_type
            raise StopIteration("captured")

        xpub_derivation.derive_address_path = patched_derive
        try:
            # ypub prefix should trigger p2sh-segwit
            _da("ypubFAKEDATA", change=0, count=1)
        except Exception:
            pass
        finally:
            xpub_derivation.derive_address_path = original_derive

        assert captured.get("address_type") == "p2sh-segwit"


class TestKeyOriginStripping:
    """Test key origin prefix handling for Sparrow/Coldcard xpubs."""

    TEST_XPUB = "xpub6CUGRUonZSQ4TWtTMmzXdrXDtypWKiKrhko4egpiMZbpiaQL2jkwSB1icqYh2cfDfVxdx4df189oLKnC5fSwqPfgyP3hooxujYzAu3fDVmz"

    def test_strip_key_origin_with_prefix(self):
        """Verify key origin prefix is correctly stripped."""
        prefixed = f"[12345678/48h/0h/0h/2h]{self.TEST_XPUB}"
        clean, origin = strip_key_origin(prefixed)
        assert clean == self.TEST_XPUB
        assert origin == "12345678/48h/0h/0h/2h"

    def test_strip_key_origin_without_prefix(self):
        """Verify xpubs without prefix are returned unchanged."""
        clean, origin = strip_key_origin(self.TEST_XPUB)
        assert clean == self.TEST_XPUB
        assert origin is None

    def test_decode_xpub_with_key_origin(self):
        """Verify decode_xpub handles key origin prefix."""
        prefixed = f"[12345678/48h/0h/0h/2h]{self.TEST_XPUB}"
        # Should not raise
        chain_code, pubkey, depth = decode_xpub(prefixed)
        assert len(chain_code) == 32
        assert len(pubkey) == 33
        assert depth == 3

    def test_decode_xpub_with_apostrophe_notation(self):
        """Verify key origin with apostrophe notation works."""
        prefixed = f"[abcd1234/48'/0'/0'/2']{self.TEST_XPUB}"
        chain_code, pubkey, depth = decode_xpub(prefixed)
        assert depth == 3

    def test_derive_addresses_with_key_origin(self):
        """Verify full address derivation works with key origin prefix."""
        prefixed = f"[12345678/84h/0h/0h]{self.TEST_XPUB}"
        addresses = derive_addresses(prefixed, change=0, count=3)
        assert len(addresses) == 3
        # Should produce valid bech32 addresses
        for addr in addresses:
            assert addr.startswith("bc1q")


class TestPathNormalization:
    """Test derivation path normalization for Sparrow/Coldcard formats."""

    def test_standard_path_unchanged(self):
        """Verify standard paths pass through unchanged."""
        assert normalize_derivation_path("m/48'/0'/0'/2'") == "m/48'/0'/0'/2'"

    def test_path_without_m_prefix(self):
        """Verify paths without m/ get the prefix added."""
        assert normalize_derivation_path("48'/0'/0'/2'") == "m/48'/0'/0'/2'"

    def test_key_origin_format(self):
        """Verify key origin format extracts the path correctly."""
        assert normalize_derivation_path("[12345678/48'/0'/0'/2']") == "m/48'/0'/0'/2'"

    def test_key_origin_with_h_notation(self):
        """Verify h notation in key origin is preserved."""
        result = normalize_derivation_path("[abcd1234/48h/0h/0h/2h]")
        assert result == "m/48h/0h/0h/2h"

    def test_empty_path(self):
        """Verify empty path returns empty string."""
        assert normalize_derivation_path("") == ""
        assert normalize_derivation_path("   ") == ""

    def test_whitespace_stripped(self):
        """Verify whitespace is stripped."""
        assert normalize_derivation_path("  m/48'/0'/0'/2'  ") == "m/48'/0'/0'/2'"
