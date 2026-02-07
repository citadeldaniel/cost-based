#!/usr/bin/env python3
"""
Debug utility for multisig address derivation.
Helps verify if derived addresses match your wallet's addresses.
"""

import sys
sys.path.insert(0, '.')

from xpub_derivation import (
    derive_multisig_addresses_with_paths,
    parse_script_type_from_path,
)


def main():
    print("=" * 70)
    print("Multisig Address Derivation Debugger")
    print("=" * 70)
    print()

    # Get xpubs
    print("Enter your cosigner xpubs (one per line, empty line when done):")
    xpubs = []
    paths = []

    i = 1
    while True:
        print(f"\nCosigner {i}:")
        path = input("  Derivation path (e.g., m/48'/0'/0'/2'): ").strip()
        if not path and i > 2:
            break

        xpub = input("  xpub: ").strip()
        if not xpub:
            if i > 2:
                break
            print("  (xpub required for first 2 cosigners)")
            continue

        xpubs.append(xpub)
        paths.append(path)
        i += 1

    if len(xpubs) < 2:
        print("\nError: Need at least 2 xpubs for multisig")
        return

    # Get M value
    m = int(input(f"\nRequired signatures (M) for {len(xpubs)}-of-N: ") or "2")

    # Detect script type from paths
    script_type = "p2sh"
    for path in paths:
        if path:
            script_type = parse_script_type_from_path(path)
            break

    print("\n" + "=" * 70)
    print("Configuration:")
    print("=" * 70)
    print(f"  M-of-N: {m}-of-{len(xpubs)}")
    print(f"  Script Type: {script_type.upper()}")

    expected_prefix = {
        "p2sh": "3...",
        "p2sh-p2wsh": "3...",
        "p2wsh": "bc1q..."
    }
    print(f"  Expected Address Format: {expected_prefix.get(script_type, 'unknown')}")

    # Derive addresses
    print("\n" + "=" * 70)
    print("Derived Addresses (first 5 receiving):")
    print("=" * 70)

    # Standard derivation (include change level)
    print(f"\nWith /change/index derivation (standard):")
    addresses = derive_multisig_addresses_with_paths(
        xpubs, m, paths,
        change=0, count=5,
        include_change_in_path=True,
        script_type=script_type
    )
    for i, addr in enumerate(addresses):
        print(f"  Index {i}: {addr}")

    # Direct derivation (no change level - if xpub already at change level)
    print(f"\nWith /index only derivation (if xpub includes change):")
    direct_addresses = derive_multisig_addresses_with_paths(
        xpubs, m, paths,
        change=0, count=5,
        include_change_in_path=False,
        script_type=script_type
    )
    for i, addr in enumerate(direct_addresses):
        print(f"  Index {i}: {addr}")

    # Ask user for their known address
    print("\n" + "=" * 70)
    known = input("Paste your first receiving address from Sparrow to verify: ").strip()

    if known:
        if known in addresses:
            idx = addresses.index(known)
            print(f"\n✓ MATCH! Found at index {idx} using /change/index derivation")
        elif known in direct_addresses:
            idx = direct_addresses.index(known)
            print(f"\n✓ MATCH! Found at index {idx} using /index only derivation")
            print("  (Your xpubs already include the change level)")
        else:
            print("\n✗ No match found in first 5 addresses.")
            print("\nPossible issues:")
            print("  1. xpubs might be at a different derivation level")
            print("  2. Cosigner order might matter for your wallet")
            print("  3. Address might be beyond index 4")


if __name__ == "__main__":
    main()
