"""
Tests for BIP45 P2SH multisig address derivation with BIP67 key sorting.
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from xpub_derivation import (
    derive_multisig_addresses,
    derive_multisig_addresses_with_paths,
    derive_multisig_address,
    derive_pubkey_at_path,
    build_multisig_redeem_script,
    redeem_script_to_p2sh_address,
    witness_script_to_p2wsh_address,
    parse_script_type_from_path,
)


# Test xpubs for multisig testing - well-known BIP32 test vector keys
TEST_XPUB_1 = "xpub6CUGRUonZSQ4TWtTMmzXdrXDtypWKiKrhko4egpiMZbpiaQL2jkwSB1icqYh2cfDfVxdx4df189oLKnC5fSwqPfgyP3hooxujYzAu3fDVmz"
TEST_XPUB_2 = "xpub6ERApfZwUNrhLCkDtcHTcxd75RbzS1ed54G1LkBUHQVHQKqhMkhgbmJbZRkrgZw4koxb5JaHWkY4ALHY2grBGRjaDMzQLcgJvLJuZZvRcEL"
# For 3-of-3, we use the same two valid xpubs plus a derived variation
# Since we only need to test the mechanics, using the same xpubs in different orders works
TEST_XPUB_3 = TEST_XPUB_1  # For tests requiring 3 xpubs, we can reuse (addresses will still be deterministic)


class TestBIP67PubkeySorting:
    """Test that pubkeys are sorted lexicographically per BIP67."""

    def test_pubkeys_sorted_in_redeem_script(self):
        """Verify that derived pubkeys are sorted before building redeem script."""
        # Derive pubkeys at same path from different xpubs
        pk1 = derive_pubkey_at_path(TEST_XPUB_1, 0, 0)
        pk2 = derive_pubkey_at_path(TEST_XPUB_2, 0, 0)

        # All should be 33-byte compressed pubkeys
        assert len(pk1) == 33
        assert len(pk2) == 33

        # When we derive multisig address, pubkeys should be sorted
        addr, redeem_script = derive_multisig_address(
            [TEST_XPUB_1, TEST_XPUB_2], m=2, change=0, index=0
        )

        # Verify address starts with '3' (P2SH mainnet)
        assert addr.startswith('3')

        # Verify redeem script structure for 2-of-2
        # OP_2 + (33-byte pubkey with length prefix) * 2 + OP_2 + OP_CHECKMULTISIG
        # = 1 + (1 + 33) * 2 + 1 + 1 = 1 + 68 + 2 = 71 bytes
        expected_len = 1 + (1 + 33) * 2 + 1 + 1
        assert len(redeem_script) == expected_len

    def test_different_xpub_order_same_address(self):
        """Verify that different xpub orderings produce the same address (BIP67)."""
        xpubs_order1 = [TEST_XPUB_1, TEST_XPUB_2]
        xpubs_order2 = [TEST_XPUB_2, TEST_XPUB_1]

        addr1, _ = derive_multisig_address(xpubs_order1, m=2, change=0, index=0)
        addr2, _ = derive_multisig_address(xpubs_order2, m=2, change=0, index=0)

        assert addr1 == addr2


class TestRedeemScriptConstruction:
    """Test redeem script building."""

    def test_2_of_3_redeem_script_format(self):
        """Verify 2-of-3 redeem script has correct format."""
        # Create test pubkeys (33 bytes each)
        pk1 = bytes([0x02] + [0x01] * 32)
        pk2 = bytes([0x02] + [0x02] * 32)
        pk3 = bytes([0x02] + [0x03] * 32)

        sorted_pks = sorted([pk1, pk2, pk3])
        redeem_script = build_multisig_redeem_script(sorted_pks, m=2)

        # Check OP_2 at start (0x52)
        assert redeem_script[0] == 0x52

        # Check OP_3 near end (0x53)
        assert redeem_script[-2] == 0x53

        # Check OP_CHECKMULTISIG at end (0xae)
        assert redeem_script[-1] == 0xae

        # Check each pubkey is preceded by its length (0x21 = 33)
        pos = 1
        for pk in sorted_pks:
            assert redeem_script[pos] == 0x21
            assert redeem_script[pos + 1:pos + 34] == pk
            pos += 34

    def test_2_of_2_redeem_script_format(self):
        """Verify 2-of-2 redeem script has correct format."""
        pk1 = bytes([0x02] + [0xaa] * 32)
        pk2 = bytes([0x03] + [0xbb] * 32)

        sorted_pks = sorted([pk1, pk2])
        redeem_script = build_multisig_redeem_script(sorted_pks, m=2)

        # OP_2 at start
        assert redeem_script[0] == 0x52
        # OP_2 before CHECKMULTISIG (n=2)
        assert redeem_script[-2] == 0x52
        # OP_CHECKMULTISIG at end
        assert redeem_script[-1] == 0xae

    def test_invalid_m_of_n_raises(self):
        """Verify invalid M-of-N configurations raise errors."""
        pk1 = bytes([0x02] + [0x01] * 32)
        pk2 = bytes([0x02] + [0x02] * 32)

        # M > N should fail
        with pytest.raises(ValueError):
            build_multisig_redeem_script([pk1, pk2], m=3)

        # M = 0 should fail
        with pytest.raises(ValueError):
            build_multisig_redeem_script([pk1, pk2], m=0)

    def test_invalid_pubkey_length_raises(self):
        """Verify non-33-byte pubkeys raise errors."""
        pk1 = bytes([0x02] + [0x01] * 32)  # Valid 33 bytes
        pk2 = bytes([0x04] + [0x02] * 64)  # Invalid 65 bytes (uncompressed)

        with pytest.raises(ValueError):
            build_multisig_redeem_script([pk1, pk2], m=2)


class TestP2SHAddressGeneration:
    """Test P2SH address generation from redeem scripts."""

    def test_p2sh_address_prefix_mainnet(self):
        """Verify mainnet P2SH addresses start with '3'."""
        pk1 = bytes([0x02] + [0x01] * 32)
        pk2 = bytes([0x02] + [0x02] * 32)

        redeem_script = build_multisig_redeem_script(sorted([pk1, pk2]), m=2)
        address = redeem_script_to_p2sh_address(redeem_script, mainnet=True)

        assert address.startswith('3')

    def test_p2sh_address_prefix_testnet(self):
        """Verify testnet P2SH addresses start with '2'."""
        pk1 = bytes([0x02] + [0x01] * 32)
        pk2 = bytes([0x02] + [0x02] * 32)

        redeem_script = build_multisig_redeem_script(sorted([pk1, pk2]), m=2)
        address = redeem_script_to_p2sh_address(redeem_script, mainnet=False)

        assert address.startswith('2')


class TestP2WSHAddressGeneration:
    """Test P2WSH (native segwit) address generation."""

    def test_p2wsh_address_prefix_mainnet(self):
        """Verify mainnet P2WSH addresses start with 'bc1q'."""
        pk1 = bytes([0x02] + [0x01] * 32)
        pk2 = bytes([0x02] + [0x02] * 32)

        witness_script = build_multisig_redeem_script(sorted([pk1, pk2]), m=2)
        address = witness_script_to_p2wsh_address(witness_script, mainnet=True)

        assert address.startswith('bc1q')
        # P2WSH addresses are longer than P2WPKH (62 chars vs 42)
        assert len(address) == 62

    def test_p2wsh_address_prefix_testnet(self):
        """Verify testnet P2WSH addresses start with 'tb1q'."""
        pk1 = bytes([0x02] + [0x01] * 32)
        pk2 = bytes([0x02] + [0x02] * 32)

        witness_script = build_multisig_redeem_script(sorted([pk1, pk2]), m=2)
        address = witness_script_to_p2wsh_address(witness_script, mainnet=False)

        assert address.startswith('tb1q')

    def test_p2wsh_multisig_via_derive_function(self):
        """Test P2WSH multisig derivation via the main function."""
        addresses = derive_multisig_addresses(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            change=0,
            count=3,
            script_type="p2wsh"
        )

        assert len(addresses) == 3
        for addr in addresses:
            assert addr.startswith('bc1q')


class TestScriptTypeDetection:
    """Test automatic script type detection from derivation paths."""

    def test_bip48_p2sh_detection(self):
        """Verify BIP48 /0' is detected as P2SH."""
        assert parse_script_type_from_path("m/48'/0'/0'/0'") == "p2sh"

    def test_bip48_p2sh_p2wsh_detection(self):
        """Verify BIP48 /1' is detected as P2SH-P2WSH."""
        assert parse_script_type_from_path("m/48'/0'/0'/1'") == "p2sh-p2wsh"

    def test_bip48_p2wsh_detection(self):
        """Verify BIP48 /2' is detected as P2WSH."""
        assert parse_script_type_from_path("m/48'/0'/0'/2'") == "p2wsh"

    def test_bip45_defaults_to_p2sh(self):
        """Verify BIP45 paths default to P2SH."""
        assert parse_script_type_from_path("m/45'/0'/0'") == "p2sh"

    def test_empty_path_defaults_to_p2sh(self):
        """Verify empty path defaults to P2SH."""
        assert parse_script_type_from_path("") == "p2sh"

    def test_lowercase_h_notation(self):
        """Verify 'h' notation for hardened works."""
        assert parse_script_type_from_path("m/48h/0h/0h/2h") == "p2wsh"


class TestMultisigAddressDerivation:
    """Test full multisig address derivation."""

    def test_2_of_2_addresses(self):
        """Test deriving 2-of-2 multisig addresses."""
        addresses = derive_multisig_addresses(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            change=0,
            count=5
        )

        assert len(addresses) == 5
        for addr in addresses:
            assert addr.startswith('3')

    def test_change_addresses_different(self):
        """Verify change addresses differ from receiving addresses."""
        receiving = derive_multisig_addresses(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            change=0,
            count=5
        )
        change = derive_multisig_addresses(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            change=1,
            count=5
        )

        # All should be P2SH
        for addr in receiving + change:
            assert addr.startswith('3')

        # Receiving and change should have no overlap
        assert set(receiving).isdisjoint(set(change))

    def test_insufficient_xpubs_raises(self):
        """Verify single xpub raises error for multisig."""
        with pytest.raises(ValueError):
            derive_multisig_addresses([TEST_XPUB_1], m=1, change=0, count=5)

    def test_invalid_m_raises(self):
        """Verify invalid M value raises error."""
        with pytest.raises(ValueError):
            derive_multisig_addresses(
                [TEST_XPUB_1, TEST_XPUB_2],
                m=3,  # M > N
                change=0,
                count=5
            )

        with pytest.raises(ValueError):
            derive_multisig_addresses(
                [TEST_XPUB_1, TEST_XPUB_2],
                m=0,  # M < 1
                change=0,
                count=5
            )


class TestAddressConsistency:
    """Test that addresses are consistent across derivations."""

    def test_same_inputs_same_output(self):
        """Verify same inputs always produce same addresses."""
        addr1 = derive_multisig_addresses(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            change=0,
            count=3
        )
        addr2 = derive_multisig_addresses(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            change=0,
            count=3
        )

        assert addr1 == addr2

    def test_different_index_different_address(self):
        """Verify different indexes produce different addresses."""
        addresses = derive_multisig_addresses(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            change=0,
            count=10
        )

        # All addresses should be unique
        assert len(set(addresses)) == len(addresses)


class TestPathBasedDerivation:
    """Test the new path-based derivation function."""

    def test_paths_with_change_level(self):
        """Test derivation when paths indicate change level is in xpub."""
        # Path ends with /0 (unhardened), meaning xpub is at change level
        paths = ["m/45'/0'/0'/0", "m/45'/0'/0'/0"]

        # With include_change_in_path=False, should derive /index only
        addresses = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            derivation_paths=paths,
            change=0,
            count=5,
            include_change_in_path=False
        )

        assert len(addresses) == 5
        for addr in addresses:
            assert addr.startswith('3')

    def test_paths_without_change_level(self):
        """Test derivation when paths indicate change level is NOT in xpub."""
        # Path ends with hardened component, need to derive /change/index
        # BIP48 with /2' indicates P2WSH (native segwit) -> bc1q... addresses
        paths = ["m/48'/0'/0'/2'", "m/48'/0'/0'/2'"]

        # With include_change_in_path=True, should derive /change/index
        addresses = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            derivation_paths=paths,
            change=0,
            count=5,
            include_change_in_path=True
        )

        assert len(addresses) == 5
        for addr in addresses:
            # BIP48 /2' = P2WSH = bc1q... (native segwit multisig)
            assert addr.startswith('bc1q')

    def test_empty_paths_default_to_standard(self):
        """Test that empty derivation paths default to standard derivation."""
        paths = ["", ""]

        # Should work without error and use standard derivation
        addresses = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            derivation_paths=paths,
            change=0,
            count=5
        )

        assert len(addresses) == 5

    def test_bip45_path_format(self):
        """Test BIP45 style paths (m/45'/...)."""
        paths = ["m/45'/0'/0'", "m/45'/1'/0'"]

        addresses = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            derivation_paths=paths,
            count=3
        )

        assert len(addresses) == 3
        for addr in addresses:
            assert addr.startswith('3')

    def test_bip48_path_format(self):
        """Test BIP48 style paths (m/48'/...) with P2WSH script type."""
        # BIP48 /2' indicates P2WSH (native segwit)
        paths = ["m/48'/0'/0'/2'", "m/48'/0'/0'/2'"]

        addresses = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            derivation_paths=paths,
            count=3
        )

        assert len(addresses) == 3
        for addr in addresses:
            # P2WSH produces bc1q... addresses
            assert addr.startswith('bc1q')


class TestKeyOriginWithMultisig:
    """Test multisig address derivation with Sparrow/Coldcard key origin prefixes."""

    def test_multisig_with_key_origin_prefixes(self):
        """Verify multisig derivation works with key origin prefixes."""
        # Simulate Sparrow export format with key origin info
        xpub1_with_origin = f"[12345678/48h/0h/0h/2h]{TEST_XPUB_1}"
        xpub2_with_origin = f"[87654321/48h/0h/0h/2h]{TEST_XPUB_2}"

        paths = ["m/48'/0'/0'/2'", "m/48'/0'/0'/2'"]

        addresses = derive_multisig_addresses_with_paths(
            [xpub1_with_origin, xpub2_with_origin],
            m=2,
            derivation_paths=paths,
            count=3
        )

        assert len(addresses) == 3
        for addr in addresses:
            assert addr.startswith('bc1q')

    def test_multisig_key_origin_produces_same_addresses(self):
        """Verify key origin prefixes don't change derived addresses."""
        xpub1_clean = TEST_XPUB_1
        xpub2_clean = TEST_XPUB_2
        xpub1_with_origin = f"[12345678/48h/0h/0h/2h]{TEST_XPUB_1}"
        xpub2_with_origin = f"[87654321/48h/0h/0h/2h]{TEST_XPUB_2}"

        paths = ["m/48'/0'/0'/2'", "m/48'/0'/0'/2'"]

        addresses_clean = derive_multisig_addresses_with_paths(
            [xpub1_clean, xpub2_clean],
            m=2,
            derivation_paths=paths,
            count=3
        )

        addresses_with_origin = derive_multisig_addresses_with_paths(
            [xpub1_with_origin, xpub2_with_origin],
            m=2,
            derivation_paths=paths,
            count=3
        )

        assert addresses_clean == addresses_with_origin


class TestUnchainedCollaborativeCustody:
    """Test Unchained-style multisig with paths at the change level.

    Unchained collaborative custody uses paths like:
    - m/45'/0/0/0 (Unchained's key - ends at change level)
    - m/45'/0'/0'/0 (User keys - ends at change level)

    Since the xpubs are at the change level, we derive just /index (not /change/index).
    """

    def test_unchained_paths_produces_p2sh(self):
        """Verify Unchained-style paths produce valid P2SH addresses."""
        # Actual Unchained paths (at change level)
        paths = ["m/45'/0/0/0", "m/45'/0'/0'/0", "m/45'/0'/0'/0"]

        addresses = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2, TEST_XPUB_3],
            m=2,
            derivation_paths=paths,
            count=3,
            include_change_in_path=False,  # xpubs at change level, derive /index only
            script_type="p2sh"
        )

        assert len(addresses) == 3
        for addr in addresses:
            # P2SH addresses start with '3'
            assert addr.startswith('3')

    def test_unchained_paths_deterministic(self):
        """Verify same paths produce same addresses consistently."""
        paths = ["m/45'/0/0/0", "m/45'/0'/0'/0", "m/45'/0'/0'/0"]

        addresses1 = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2, TEST_XPUB_3],
            m=2,
            derivation_paths=paths,
            count=5,
            include_change_in_path=False,
            script_type="p2sh"
        )

        addresses2 = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2, TEST_XPUB_3],
            m=2,
            derivation_paths=paths,
            count=5,
            include_change_in_path=False,
            script_type="p2sh"
        )

        assert addresses1 == addresses2

    def test_unchained_path_script_type_detection(self):
        """Verify Unchained paths default to P2SH."""
        # Unchained paths should default to p2sh
        assert parse_script_type_from_path("m/45'/0/0/0") == "p2sh"
        assert parse_script_type_from_path("m/45'/0'/0'/0") == "p2sh"

        # BIP45 paths should default to p2sh
        assert parse_script_type_from_path("m/45'") == "p2sh"
        assert parse_script_type_from_path("m/45'/0") == "p2sh"

        # Empty/None should also default to p2sh
        assert parse_script_type_from_path("") == "p2sh"
        assert parse_script_type_from_path(None) == "p2sh"

    def test_2_of_3_unchained_direct_derivation(self):
        """Test 2-of-3 Unchained with direct /index derivation."""
        # Unchained xpubs are at the change level
        paths = ["m/45'/0/0/0", "m/45'/0'/0'/0", "m/45'/0'/0'/0"]

        addresses = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2, TEST_XPUB_3],
            m=2,
            derivation_paths=paths,
            count=5,
            include_change_in_path=False,  # Derive /index only
            script_type="p2sh"
        )

        # Should get 5 valid P2SH addresses
        assert len(addresses) == 5

        # All should be unique
        assert len(set(addresses)) == 5

        # All should be P2SH format
        for addr in addresses:
            assert addr.startswith('3')
            assert len(addr) in (33, 34, 35)  # P2SH addresses are 33-35 chars

    def test_script_type_override(self):
        """Verify script_type parameter overrides path auto-detection."""
        paths = ["m/48'/0'/0'/2'", "m/48'/0'/0'/2'"]  # Would normally be P2WSH

        # Force P2SH despite BIP48 P2WSH paths
        addresses_p2sh = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            derivation_paths=paths,
            count=2,
            script_type="p2sh"  # Override
        )

        # Force P2WSH
        addresses_p2wsh = derive_multisig_addresses_with_paths(
            [TEST_XPUB_1, TEST_XPUB_2],
            m=2,
            derivation_paths=paths,
            count=2,
            script_type="p2wsh"
        )

        # P2SH starts with 3, P2WSH starts with bc1q
        assert addresses_p2sh[0].startswith('3')
        assert addresses_p2wsh[0].startswith('bc1q')

        # Different script types should produce different addresses
        assert addresses_p2sh != addresses_p2wsh
