"""Integration tests — end-to-end pipeline using fixture data and mock electrs."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from app import Lot, Disposal, match_lots, enrich_transactions


def hifo_match(lots, disposals):
    """Backwards-compatible wrapper for HIFO matching."""
    return match_lots(lots, disposals, method="HIFO")


class MockElectrsClient:
    def __init__(self, tx_cache=None):
        self.tx_cache = tx_cache or {}

    def get_transaction(self, txid, verbose=True):
        if txid not in self.tx_cache:
            raise RuntimeError(f"Transaction {txid} not found")
        return self.tx_cache[txid]


RECV_TXID = "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90"
SEND_TXID = "f0e1d2c3b4a59687706152433425160798a9bacbdcedfe0f1021324354657687"


class TestFullPipeline:
    def test_end_to_end_cost_basis(self, populated_db, fixture_data):
        db, wallet_id = populated_db

        # Build mock electrs with all transactions
        tx_cache = {}
        tx_cache.update(fixture_data["transactions"])
        tx_cache.update(fixture_data["prev_transactions"])
        electrs = MockElectrsClient(tx_cache)

        # Enrich all transactions
        all_txids = set(fixture_data["transactions"].keys())
        count = enrich_transactions(wallet_id, all_txids, electrs, db)
        assert count == 2

        # Read enriched data
        txs = db.get_transactions(wallet_id)
        assert len(txs) == 2

        recv_tx = db.get_transaction_by_txid(wallet_id, RECV_TXID)
        send_tx = db.get_transaction_by_txid(wallet_id, SEND_TXID)

        assert recv_tx["tx_type"] == "receive"
        assert recv_tx["amount_btc"] == pytest.approx(0.00025, abs=1e-8)
        assert send_tx["tx_type"] == "send"

        # Build lots and disposals with known prices
        receive_price = 98024.0   # $/BTC at receive time
        send_price = 77600.0      # $/BTC at send time

        lots = [Lot(
            id=0, txid=RECV_TXID, date="2024-11-24",
            amount_btc=recv_tx["amount_btc"],
            cost_basis_fiat=recv_tx["amount_btc"] * receive_price,
            currency="USD",
        )]

        send_amount = abs(send_tx["amount_btc"])
        disposals = [Disposal(
            id=0, txid=SEND_TXID, date="2025-07-02",
            amount_btc=send_amount,
            proceeds_fiat=send_amount * send_price,
            currency="USD",
        )]

        events, summary = hifo_match(lots, disposals)

        # Verify summary
        assert summary["total_btc_received"] == pytest.approx(0.00025, abs=1e-8)
        assert summary["total_btc_spent"] == pytest.approx(send_amount, abs=1e-8)

        # Gain should be negative (loss of ~$2.07)
        assert summary["total_gain_fiat"] < 0
        assert summary["total_gain_fiat"] == pytest.approx(-2.07, abs=0.15)


class TestReceiveOnlyWallet:
    def test_no_disposals(self, populated_db, fixture_data):
        db, wallet_id = populated_db

        # Only enrich the receive transaction
        tx_cache = {}
        tx_cache.update(fixture_data["transactions"])
        tx_cache.update(fixture_data["prev_transactions"])
        electrs = MockElectrsClient(tx_cache)
        enrich_transactions(wallet_id, {RECV_TXID}, electrs, db)

        recv_tx = db.get_transaction_by_txid(wallet_id, RECV_TXID)

        lots = [Lot(
            id=0, txid=RECV_TXID, date="2024-11-24",
            amount_btc=recv_tx["amount_btc"],
            cost_basis_fiat=recv_tx["amount_btc"] * 98024.0,
            currency="USD",
        )]

        events, summary = hifo_match(lots, [])

        assert summary["total_btc_received"] == pytest.approx(0.00025, abs=1e-8)
        assert summary["total_btc_spent"] == 0.0
        assert summary["total_gain_fiat"] == 0.0
        assert len(events) == 1
        assert events[0]["type"] == "receive"
