"""Database operation tests."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import sqlite3
import pytest
from database import Database


class TestWalletCRUD:
    def test_add_get_list_delete(self, test_db):
        db = test_db
        wid = db.add_wallet("My Wallet", "hash_abc")
        assert wid > 0

        wallet = db.get_wallet(wid)
        assert wallet is not None
        assert wallet["label"] == "My Wallet"
        assert wallet["xpub_hash"] == "hash_abc"

        wallets = db.list_wallets()
        assert len(wallets) == 1

        db.delete_wallet(wid)
        assert db.get_wallet(wid) is None
        assert len(db.list_wallets()) == 0


class TestDuplicateWallet:
    def test_xpub_hash_uniqueness(self, test_db):
        db = test_db
        db.add_wallet("W1", "same_hash")
        with pytest.raises(sqlite3.IntegrityError):
            db.add_wallet("W2", "same_hash")


class TestAddressStorage:
    def test_add_and_retrieve(self, test_db):
        db = test_db
        wid = db.add_wallet("W", "h1")
        db.add_address(wid, "bc1qtest1", "m/0/0", 0, 0)
        db.add_address(wid, "bc1qtest2", "m/0/1", 0, 1)

        addrs = db.get_addresses(wid)
        assert len(addrs) == 2
        assert addrs[0]["address"] == "bc1qtest1"

    def test_derivation_path_uniqueness(self, test_db):
        db = test_db
        wid = db.add_wallet("W", "h2")
        db.add_address(wid, "bc1qa", "m/0/0", 0, 0)
        # INSERT OR IGNORE — should not raise, but should not duplicate
        db.add_address(wid, "bc1qb", "m/0/0", 0, 0)
        addrs = db.get_addresses(wid)
        assert len(addrs) == 1


class TestTransactionStorage:
    def test_add_get_and_get_by_txid(self, test_db):
        db = test_db
        wid = db.add_wallet("W", "h3")
        tid = db.add_transaction(wid, "txid_abc", 100, 1700000000, "receive", 0.5)
        assert tid > 0

        txs = db.get_transactions(wid)
        assert len(txs) == 1
        assert txs[0]["txid"] == "txid_abc"

        tx = db.get_transaction_by_txid(wid, "txid_abc")
        assert tx is not None
        assert tx["amount_btc"] == 0.5


class TestTransactionUpdate:
    def test_update_details(self, test_db):
        db = test_db
        wid = db.add_wallet("W", "h4")
        tid = db.add_transaction(wid, "txid_upd", 100, None, "unknown", 0.0)

        db.update_transaction_details(
            transaction_id=tid,
            timestamp=1700000000,
            tx_type="receive",
            amount_btc=0.001,
            fee_btc=0.00001,
            confirmations=6,
            raw_data={"test": True},
        )

        tx = db.get_transaction_by_txid(wid, "txid_upd")
        assert tx["tx_type"] == "receive"
        assert tx["amount_btc"] == pytest.approx(0.001)
        assert tx["fee_btc"] == pytest.approx(0.00001)
        assert tx["confirmations"] == 6


class TestInputOutputStorage:
    def test_add_and_clear(self, test_db):
        db = test_db
        wid = db.add_wallet("W", "h5")
        tid = db.add_transaction(wid, "txid_io", 100, 1700000000, "receive", 0.1)

        in_id = db.add_tx_input(tid, "prev_txid", 0, "bc1qaddr", 0.2)
        out_id = db.add_tx_output(tid, 0, "bc1qout", 0.1)
        assert in_id > 0
        assert out_id > 0

        # Verify rows exist
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as cnt FROM tx_inputs WHERE transaction_id = ?", (tid,))
            assert cursor.fetchone()["cnt"] == 1
            cursor.execute("SELECT COUNT(*) as cnt FROM tx_outputs WHERE transaction_id = ?", (tid,))
            assert cursor.fetchone()["cnt"] == 1

        # Clear
        db.clear_tx_io(tid)
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as cnt FROM tx_inputs WHERE transaction_id = ?", (tid,))
            assert cursor.fetchone()["cnt"] == 0
            cursor.execute("SELECT COUNT(*) as cnt FROM tx_outputs WHERE transaction_id = ?", (tid,))
            assert cursor.fetchone()["cnt"] == 0


class TestWalletCascadeDelete:
    def test_delete_removes_all_associated_data(self, test_db):
        db = test_db
        wid = db.add_wallet("W", "h6")
        db.add_address(wid, "bc1qcasc", "m/0/0", 0, 0)
        tid = db.add_transaction(wid, "txid_casc", 100, 1700000000, "receive", 0.1)
        db.add_tx_input(tid, "prev", 0, "bc1qin", 0.2)
        db.add_tx_output(tid, 0, "bc1qout", 0.1)

        db.delete_wallet(wid)

        assert db.get_wallet(wid) is None
        assert len(db.get_addresses(wid)) == 0
        assert len(db.get_transactions(wid)) == 0

        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as cnt FROM tx_inputs WHERE transaction_id = ?", (tid,))
            assert cursor.fetchone()["cnt"] == 0
            cursor.execute("SELECT COUNT(*) as cnt FROM tx_outputs WHERE transaction_id = ?", (tid,))
            assert cursor.fetchone()["cnt"] == 0


class TestPriceCache:
    def test_cache_get_clear(self, test_db):
        db = test_db
        db.cache_price(1700000000, "USD", 45000.0)

        price = db.get_cached_price(1700000000, "USD")
        assert price == pytest.approx(45000.0)

        # Miss
        assert db.get_cached_price(1700000000, "EUR") is None
        assert db.get_cached_price(9999999, "USD") is None

        db.clear_price_cache()
        assert db.get_cached_price(1700000000, "USD") is None
