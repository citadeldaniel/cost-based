"""Cost basis matcher unit tests (HIFO, FIFO, LIFO)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from app import Lot, Disposal, match_lots


def hifo_match(lots, disposals):
    """Backwards-compatible wrapper for HIFO matching."""
    return match_lots(lots, disposals, method="HIFO")


def _lot(id, amount, cost, txid="tx_recv", date="2024-01-01", currency="USD"):
    return Lot(id=id, txid=txid, date=date, amount_btc=amount,
               cost_basis_fiat=cost, currency=currency)


def _disposal(id, amount, proceeds, txid="tx_send", date="2024-06-01", currency="USD"):
    return Disposal(id=id, txid=txid, date=date, amount_btc=amount,
                    proceeds_fiat=proceeds, currency=currency)


class TestHIFOSingleReceiveNoDisposal:
    def test_events_and_summary(self):
        lots = [_lot(0, 1.0, 50000.0)]
        events, summary = hifo_match(lots, [])

        assert len(events) == 1
        assert events[0]["type"] == "receive"
        assert events[0]["amount_btc"] == 1.0
        assert events[0]["cost_basis_fiat"] == 50000.0
        assert summary["total_btc_received"] == 1.0
        assert summary["total_btc_spent"] == 0.0
        assert summary["total_gain_fiat"] == 0.0


class TestHIFOFullDisposal:
    def test_gain_calculation(self):
        lots = [_lot(0, 1.0, 50000.0)]
        disposals = [_disposal(0, 1.0, 60000.0)]
        events, summary = hifo_match(lots, disposals)

        spend_events = [e for e in events if e["type"] == "send"]
        assert len(spend_events) == 1
        assert spend_events[0]["proceeds_fiat"] == 60000.0
        assert spend_events[0]["cost_basis_fiat"] == pytest.approx(50000.0)
        assert spend_events[0]["gain_fiat"] == pytest.approx(10000.0)
        assert summary["total_gain_fiat"] == pytest.approx(10000.0)


class TestHIFOPartialDisposal:
    def test_lot_partially_consumed(self):
        lots = [_lot(0, 2.0, 100000.0)]
        disposals = [_disposal(0, 0.5, 30000.0)]
        events, summary = hifo_match(lots, disposals)

        spend_events = [e for e in events if e["type"] == "send"]
        assert len(spend_events) == 1
        # Cost basis for 0.5 BTC out of 2.0 BTC at $100k = $25k
        assert spend_events[0]["cost_basis_fiat"] == pytest.approx(25000.0)
        assert spend_events[0]["gain_fiat"] == pytest.approx(5000.0)
        assert summary["total_btc_spent"] == pytest.approx(0.5)


class TestHIFOOrdering:
    def test_highest_cost_lot_consumed_first(self):
        lots = [
            _lot(0, 1.0, 40000.0, txid="low"),    # $40k/BTC
            _lot(1, 1.0, 60000.0, txid="high"),    # $60k/BTC
            _lot(2, 1.0, 50000.0, txid="mid"),     # $50k/BTC
        ]
        disposals = [_disposal(0, 1.0, 55000.0)]
        events, summary = hifo_match(lots, disposals)

        spend_events = [e for e in events if e["type"] == "send"]
        # Should consume the $60k lot first
        assert spend_events[0]["cost_basis_fiat"] == pytest.approx(60000.0)
        assert spend_events[0]["gain_fiat"] == pytest.approx(-5000.0)


class TestHIFOMultipleDisposals:
    def test_lot_depletion_across_disposals(self):
        lots = [
            _lot(0, 1.0, 60000.0),  # $60k/BTC
            _lot(1, 1.0, 40000.0),  # $40k/BTC
        ]
        disposals = [
            _disposal(0, 0.5, 32000.0),
            _disposal(1, 1.0, 55000.0),
        ]
        events, summary = hifo_match(lots, disposals)

        spend_events = [e for e in events if e["type"] == "send"]
        assert len(spend_events) == 2

        # First disposal: 0.5 BTC from $60k lot → cost = $30k
        assert spend_events[0]["cost_basis_fiat"] == pytest.approx(30000.0)

        # Second disposal: 0.5 remaining from $60k lot ($30k) + 0.5 from $40k lot ($20k) = $50k
        assert spend_events[1]["cost_basis_fiat"] == pytest.approx(50000.0)

        assert summary["total_btc_spent"] == pytest.approx(1.5)


class TestHIFODisposalExceedsLots:
    def test_raises_value_error(self):
        lots = [_lot(0, 0.5, 25000.0)]
        disposals = [_disposal(0, 1.0, 60000.0)]
        with pytest.raises(ValueError, match="Not enough BTC"):
            hifo_match(lots, disposals)


class TestHIFORealData:
    def test_fixture_receive_and_send(self):
        """Use fixture receive ($98,024/BTC) and send ($77,600/BTC)."""
        receive_amount = 0.00025
        receive_price = 98024.0
        receive_cost = receive_amount * receive_price  # $24.506

        send_amount = 0.00010141
        send_price = 77600.0
        send_proceeds = send_amount * send_price  # ~$7.869416

        lots = [Lot(id=0, txid="6fa6db...", date="2024-11-24",
                     amount_btc=receive_amount,
                     cost_basis_fiat=receive_cost, currency="USD")]
        disposals = [Disposal(id=0, txid="34249a...", date="2025-07-02",
                              amount_btc=send_amount,
                              proceeds_fiat=send_proceeds, currency="USD")]

        events, summary = hifo_match(lots, disposals)

        # Cost basis for send: (0.00010141 / 0.00025) * 24.506 = ~$9.939...
        expected_cost = (send_amount / receive_amount) * receive_cost
        expected_gain = send_proceeds - expected_cost

        assert summary["total_gain_fiat"] == pytest.approx(expected_gain, abs=0.01)
        # The gain should be negative (loss) around -$2.07
        assert summary["total_gain_fiat"] < 0


class TestHIFOZeroAmountEdge:
    def test_dust_amount_near_threshold(self):
        lots = [_lot(0, 1e-13, 0.000005)]
        # Amount below threshold (1e-12) means the lot is effectively empty
        disposals = [_disposal(0, 0.001, 50.0)]
        with pytest.raises(ValueError, match="Not enough BTC"):
            hifo_match(lots, disposals)


class TestFIFOOrdering:
    """Test FIFO (First-In, First-Out) cost basis method."""

    def test_earliest_lot_consumed_first(self):
        lots = [
            _lot(0, 1.0, 40000.0, txid="first"),   # First purchase at $40k/BTC
            _lot(1, 1.0, 60000.0, txid="second"),  # Second purchase at $60k/BTC
            _lot(2, 1.0, 50000.0, txid="third"),   # Third purchase at $50k/BTC
        ]
        disposals = [_disposal(0, 1.0, 55000.0)]
        events, summary = match_lots(lots, disposals, method="FIFO")

        spend_events = [e for e in events if e["type"] == "send"]
        # Should consume the first lot ($40k)
        assert spend_events[0]["cost_basis_fiat"] == pytest.approx(40000.0)
        assert spend_events[0]["gain_fiat"] == pytest.approx(15000.0)
        assert summary["method"] == "FIFO"

    def test_fifo_multiple_disposals(self):
        lots = [
            _lot(0, 1.0, 30000.0),  # First at $30k
            _lot(1, 1.0, 50000.0),  # Second at $50k
            _lot(2, 1.0, 40000.0),  # Third at $40k
        ]
        disposals = [
            _disposal(0, 1.5, 67500.0),  # Sell 1.5 BTC at $45k
        ]
        events, summary = match_lots(lots, disposals, method="FIFO")

        spend_events = [e for e in events if e["type"] == "send"]
        # First lot fully consumed ($30k) + 0.5 of second lot ($25k) = $55k cost basis
        assert spend_events[0]["cost_basis_fiat"] == pytest.approx(55000.0)


class TestLIFOOrdering:
    """Test LIFO (Last-In, First-Out) cost basis method."""

    def test_latest_lot_consumed_first(self):
        lots = [
            _lot(0, 1.0, 40000.0, txid="first"),   # First purchase at $40k/BTC
            _lot(1, 1.0, 60000.0, txid="second"),  # Second purchase at $60k/BTC
            _lot(2, 1.0, 50000.0, txid="third"),   # Third purchase at $50k/BTC
        ]
        disposals = [_disposal(0, 1.0, 55000.0)]
        events, summary = match_lots(lots, disposals, method="LIFO")

        spend_events = [e for e in events if e["type"] == "send"]
        # Should consume the last lot ($50k)
        assert spend_events[0]["cost_basis_fiat"] == pytest.approx(50000.0)
        assert spend_events[0]["gain_fiat"] == pytest.approx(5000.0)
        assert summary["method"] == "LIFO"

    def test_lifo_multiple_disposals(self):
        lots = [
            _lot(0, 1.0, 30000.0),  # First at $30k
            _lot(1, 1.0, 50000.0),  # Second at $50k
            _lot(2, 1.0, 40000.0),  # Third at $40k
        ]
        disposals = [
            _disposal(0, 1.5, 67500.0),  # Sell 1.5 BTC at $45k
        ]
        events, summary = match_lots(lots, disposals, method="LIFO")

        spend_events = [e for e in events if e["type"] == "send"]
        # Third lot fully consumed ($40k) + 0.5 of second lot ($25k) = $65k cost basis
        assert spend_events[0]["cost_basis_fiat"] == pytest.approx(65000.0)


class TestMethodComparison:
    """Test that different methods produce different results."""

    def test_all_methods_produce_valid_output(self):
        lots = [
            _lot(0, 1.0, 30000.0),
            _lot(1, 1.0, 60000.0),
            _lot(2, 1.0, 45000.0),
        ]
        disposals = [_disposal(0, 1.0, 50000.0)]

        for method in ["HIFO", "FIFO", "LIFO"]:
            events, summary = match_lots(lots, disposals, method=method)
            assert summary["total_btc_spent"] == pytest.approx(1.0)
            assert summary["method"] == method
            assert len([e for e in events if e["type"] == "send"]) == 1

    def test_methods_yield_different_gains(self):
        lots = [
            _lot(0, 1.0, 30000.0),  # $30k cost
            _lot(1, 1.0, 60000.0),  # $60k cost
        ]
        disposals = [_disposal(0, 1.0, 50000.0)]  # Sell at $50k

        _, hifo_summary = match_lots(lots, disposals, method="HIFO")
        _, fifo_summary = match_lots(lots, disposals, method="FIFO")
        _, lifo_summary = match_lots(lots, disposals, method="LIFO")

        # HIFO uses $60k lot: gain = 50k - 60k = -10k
        assert hifo_summary["total_gain_fiat"] == pytest.approx(-10000.0)

        # FIFO uses $30k lot: gain = 50k - 30k = 20k
        assert fifo_summary["total_gain_fiat"] == pytest.approx(20000.0)

        # LIFO uses $60k lot (latest): gain = 50k - 60k = -10k
        assert lifo_summary["total_gain_fiat"] == pytest.approx(-10000.0)


class TestFIFOLIFOOrderingFromDB:
    """Verify FIFO/LIFO work correctly when lots are built from DB-ordered transactions.

    Regression test: get_transactions must return ORDER BY timestamp ASC so that
    lot IDs assigned sequentially correspond to chronological order.
    FIFO (min id) must pick the oldest lot; LIFO (max id) must pick the newest.
    """

    def test_fifo_picks_oldest_from_db_order(self, test_db):
        """Simulate the compute_cost_basis pipeline using DB ordering."""
        db = test_db
        wallet_id = db.add_wallet("FIFO Test", "hash_fifo_test")

        # Insert three receives with ascending timestamps
        db.add_transaction(wallet_id, "tx_old", block_height=100, timestamp=1000000,
                           tx_type="receive", amount_btc=1.0)
        db.add_transaction(wallet_id, "tx_mid", block_height=200, timestamp=2000000,
                           tx_type="receive", amount_btc=1.0)
        db.add_transaction(wallet_id, "tx_new", block_height=300, timestamp=3000000,
                           tx_type="receive", amount_btc=1.0)

        # Build lots from DB order (same as compute_cost_basis does)
        transactions = db.get_transactions(wallet_id)
        lots = []
        lot_id = 0
        prices = {"tx_old": 30000.0, "tx_mid": 50000.0, "tx_new": 40000.0}
        for tx in transactions:
            if tx["tx_type"] == "receive":
                lots.append(Lot(
                    id=lot_id, txid=tx["txid"], date="2024-01-01",
                    amount_btc=tx["amount_btc"],
                    cost_basis_fiat=tx["amount_btc"] * prices[tx["txid"]],
                    currency="USD",
                ))
                lot_id += 1

        disposals = [Disposal(id=0, txid="tx_sell", date="2024-06-01",
                              amount_btc=1.0, proceeds_fiat=45000.0, currency="USD")]

        # FIFO must pick the oldest (tx_old at $30k)
        _, fifo_summary = match_lots(lots, disposals, method="FIFO")
        assert fifo_summary["total_gain_fiat"] == pytest.approx(15000.0)  # 45k - 30k

        # LIFO must pick the newest (tx_new at $40k)
        _, lifo_summary = match_lots(lots, disposals, method="LIFO")
        assert lifo_summary["total_gain_fiat"] == pytest.approx(5000.0)  # 45k - 40k
