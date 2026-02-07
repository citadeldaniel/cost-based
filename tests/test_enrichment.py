"""Transaction enrichment tests using a mock electrs client."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from app import enrich_transactions


class MockElectrsClient:
    """Mock electrs client that returns fixture data from a dict lookup."""

    def __init__(self, tx_cache=None):
        self.tx_cache = tx_cache or {}

    def get_transaction(self, txid, verbose=True):
        if txid not in self.tx_cache:
            raise RuntimeError(f"Transaction {txid} not found")
        return self.tx_cache[txid]


@pytest.fixture
def mock_electrs(fixture_data):
    """Build a MockElectrsClient with all fixture transactions."""
    cache = {}
    cache.update(fixture_data["transactions"])
    cache.update(fixture_data["prev_transactions"])
    return MockElectrsClient(cache)


RECV_TXID = "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90"
SEND_TXID = "f0e1d2c3b4a59687706152433425160798a9bacbdcedfe0f1021324354657687"


class TestReceiveClassification:
    def test_receive_type_and_amount(self, populated_db, mock_electrs):
        db, wallet_id = populated_db
        count = enrich_transactions(wallet_id, {RECV_TXID}, mock_electrs, db)
        assert count == 1

        tx = db.get_transaction_by_txid(wallet_id, RECV_TXID)
        assert tx["tx_type"] == "receive"
        assert tx["amount_btc"] == pytest.approx(0.00025, abs=1e-8)


class TestSendClassification:
    def test_send_type_and_amount(self, populated_db, mock_electrs):
        db, wallet_id = populated_db
        # Enrich receive first (needed as prev tx for send)
        enrich_transactions(wallet_id, {RECV_TXID}, mock_electrs, db)
        count = enrich_transactions(wallet_id, {SEND_TXID}, mock_electrs, db)
        assert count == 1

        tx = db.get_transaction_by_txid(wallet_id, SEND_TXID)
        assert tx["tx_type"] == "send"
        # Send amount = -(wallet_input - wallet_output)
        # wallet_input = 0.00025 (from recv tx vout 1)
        # wallet_output = 0.00014859 (change address)
        expected = -(0.00025 - 0.00014859)
        assert tx["amount_btc"] == pytest.approx(expected, abs=1e-8)


class TestFeeCalculation:
    def test_receive_tx_fee(self, populated_db, mock_electrs):
        db, wallet_id = populated_db
        enrich_transactions(wallet_id, {RECV_TXID}, mock_electrs, db)
        tx = db.get_transaction_by_txid(wallet_id, RECV_TXID)
        # Fee = total_input - total_output
        # Input: prev tx vout 8 = 0.02129683
        # Output: 0.02103421 + 0.00025 = 0.02128421
        expected_fee = 0.02129683 - (0.02103421 + 0.00025)
        assert tx["fee_btc"] == pytest.approx(expected_fee, abs=1e-8)

    def test_send_tx_fee(self, populated_db, mock_electrs):
        db, wallet_id = populated_db
        enrich_transactions(wallet_id, {RECV_TXID, SEND_TXID}, mock_electrs, db)
        tx = db.get_transaction_by_txid(wallet_id, SEND_TXID)
        # Input: 0.00025 (recv tx vout 1)
        # Output: 0.0001 + 0.00014859 = 0.00024859
        expected_fee = 0.00025 - (0.0001 + 0.00014859)
        assert tx["fee_btc"] == pytest.approx(expected_fee, abs=1e-8)


class TestInputOutputStorage:
    def test_io_rows_created(self, populated_db, mock_electrs):
        db, wallet_id = populated_db
        enrich_transactions(wallet_id, {RECV_TXID}, mock_electrs, db)

        tx = db.get_transaction_by_txid(wallet_id, RECV_TXID)
        tid = tx["id"]

        # Check inputs and outputs exist
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tx_inputs WHERE transaction_id = ?", (tid,))
            inputs = cursor.fetchall()
            cursor.execute("SELECT * FROM tx_outputs WHERE transaction_id = ?", (tid,))
            outputs = cursor.fetchall()

        assert len(inputs) == 1  # one vin
        assert len(outputs) == 2  # two vouts


class TestReEnrichmentSafety:
    def test_old_io_rows_cleared(self, populated_db, mock_electrs):
        db, wallet_id = populated_db

        # Enrich twice
        enrich_transactions(wallet_id, {RECV_TXID}, mock_electrs, db)
        enrich_transactions(wallet_id, {RECV_TXID}, mock_electrs, db)

        tx = db.get_transaction_by_txid(wallet_id, RECV_TXID)
        tid = tx["id"]

        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as cnt FROM tx_inputs WHERE transaction_id = ?", (tid,))
            input_count = cursor.fetchone()["cnt"]
            cursor.execute("SELECT COUNT(*) as cnt FROM tx_outputs WHERE transaction_id = ?", (tid,))
            output_count = cursor.fetchone()["cnt"]

        # Should not double up — only 1 input, 2 outputs
        assert input_count == 1
        assert output_count == 2


class TestMissingPrevTx:
    def test_graceful_handling(self, populated_db, fixture_data):
        db, wallet_id = populated_db
        # Only include the recv tx itself, not its prev tx
        electrs = MockElectrsClient({
            RECV_TXID: fixture_data["transactions"][RECV_TXID]
        })
        count = enrich_transactions(wallet_id, {RECV_TXID}, electrs, db)
        # Should still enrich (inputs just won't have resolved values)
        assert count == 1
        tx = db.get_transaction_by_txid(wallet_id, RECV_TXID)
        assert tx["tx_type"] == "receive"
