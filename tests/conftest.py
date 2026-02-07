import json
import os
import tempfile

import pytest

# Ensure project root is importable
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import Database


FIXTURES_PATH = os.path.join(os.path.dirname(__file__), "fixtures", "wallet_transactions.json")


@pytest.fixture
def fixture_data():
    """Load wallet transaction fixture data."""
    with open(FIXTURES_PATH) as f:
        return json.load(f)


@pytest.fixture
def test_db():
    """Create a fresh temporary SQLite database, tear down after test."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    db = Database(path)
    yield db
    os.unlink(path)


@pytest.fixture
def wallet_addresses(fixture_data):
    """Set of all wallet addresses (receiving + change) from fixture."""
    return set(fixture_data["receiving_addresses"] + fixture_data["change_addresses"])


@pytest.fixture
def populated_db(test_db, fixture_data):
    """A test_db pre-loaded with wallet, addresses, and enriched transactions."""
    db = test_db
    xpub_hash = "test_xpub_hash_for_fixtures"
    wallet_id = db.add_wallet("Test Wallet", xpub_hash)

    # Add receiving addresses
    for i, addr in enumerate(fixture_data["receiving_addresses"]):
        db.add_address(wallet_id, addr, f"m/0/{i}", 0, i)

    # Add change addresses
    for i, addr in enumerate(fixture_data["change_addresses"]):
        db.add_address(wallet_id, addr, f"m/1/{i}", 1, i)

    # Add transactions (both wallet txids)
    for txid, tx_data in fixture_data["transactions"].items():
        height = tx_data.get("blockheight", 0)
        db.add_transaction(
            wallet_id=wallet_id,
            txid=txid,
            block_height=height,
            timestamp=None,
            tx_type="unknown",
            amount_btc=0.0,
            raw_data=tx_data,
        )

    return db, wallet_id
