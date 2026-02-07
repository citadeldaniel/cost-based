"""CSV export format verification tests.

Verifies that cost-basis data produces correct CSV output for:
- CoinTracker: https://support.cointracker.io/hc/en-us/articles/4413071299729
- Ghostfolio: https://ghostfol.io

CoinTracker spec:
  Headers: Date,Received Quantity,Received Currency,Sent Quantity,Sent Currency,Fee Amount,Fee Currency,Tag
  Date format: MM/DD/YYYY HH:MM:SS (time optional) — MM/DD/YYYY minimum
  Numbers only (no negatives), blank cells for N/A fields

Ghostfolio spec:
  Headers: Date,Symbol,Type,Quantity,Unit Price,Currency,Fee,Note
  Date format: YYYY-MM-DD
  Type: BUY or SELL
  Unit Price: price per unit at time of transaction
"""

import csv
import io
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from app import Lot, Disposal, match_lots


# ----- CSV generation functions (Python reference matching spec) -----

def generate_cointracker_csv(events, summary, wallet_label="Wallet"):
    """Generate CoinTracker-format CSV from cost-basis events.

    CoinTracker format:
        Date,Received Quantity,Received Currency,Sent Quantity,Sent Currency,Fee Amount,Fee Currency,Tag
        Date must be MM/DD/YYYY (not YYYY-MM-DD).
        Tag contains the wallet label (no txids or on-chain data).
    """
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Date", "Received Quantity", "Received Currency",
        "Sent Quantity", "Sent Currency",
        "Fee Amount", "Fee Currency", "Tag"
    ])

    for e in events:
        date_str = _convert_date_to_cointracker(e.get("date", ""))
        if e["type"] == "receive":
            writer.writerow([date_str, e["amount_btc"], "BTC", "", "", "", "", wallet_label])
        elif e["type"] == "send":
            writer.writerow([date_str, "", "", e["amount_btc"], "BTC", "", "", wallet_label])

    return output.getvalue()


def generate_ghostfolio_csv(events, summary, wallet_label="Wallet"):
    """Generate Ghostfolio-format CSV from cost-basis events.

    Ghostfolio format:
        Date,Symbol,Type,Quantity,Unit Price,Currency,Fee,Note
        Date is YYYY-MM-DD.
        Type: BUY (receive) or SELL (send).
        Unit Price: acquisition price for BUY, sale price for SELL.
        Note contains the wallet label (no txids or on-chain data).
    """
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Symbol", "Type", "Quantity", "Unit Price", "Currency", "Fee", "Note"])

    currency = summary.get("currency", "USD")

    for e in events:
        date_str = e.get("date", "")
        amount = e["amount_btc"]
        tx_type = "BUY" if e["type"] == "receive" else "SELL"

        if tx_type == "BUY":
            unit_price = round(e["cost_basis_fiat"] / amount, 2) if amount > 0 else 0
        else:
            # SELL: unit price = sale proceeds per BTC
            unit_price = round(e["proceeds_fiat"] / amount, 2) if amount > 0 else 0

        writer.writerow([date_str, "BTC", tx_type, amount, unit_price, currency, 0, wallet_label])

    return output.getvalue()


def _convert_date_to_cointracker(date_str):
    """Convert YYYY-MM-DD to MM/DD/YYYY for CoinTracker."""
    if not date_str or len(date_str) < 10:
        return date_str
    parts = date_str[:10].split("-")
    if len(parts) == 3:
        return f"{parts[1]}/{parts[2]}/{parts[0]}"
    return date_str


# ----- Test helpers -----

def _lot(id, amount, cost, txid="tx_recv", date="2024-01-15", currency="USD"):
    return Lot(id=id, txid=txid, date=date, amount_btc=amount,
               cost_basis_fiat=cost, currency=currency)


def _disposal(id, amount, proceeds, txid="tx_send", date="2024-06-20", currency="USD"):
    return Disposal(id=id, txid=txid, date=date, amount_btc=amount,
                    proceeds_fiat=proceeds, currency=currency)


def _parse_csv(csv_text):
    """Parse CSV text into list of rows (each row is a list of strings)."""
    reader = csv.reader(io.StringIO(csv_text))
    return list(reader)


# ===== CoinTracker format tests =====

class TestCoinTrackerHeaders:
    def test_header_row(self):
        events, summary = match_lots([_lot(0, 1.0, 50000)], [])
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        assert rows[0] == [
            "Date", "Received Quantity", "Received Currency",
            "Sent Quantity", "Sent Currency",
            "Fee Amount", "Fee Currency", "Tag"
        ]

    def test_eight_columns_per_row(self):
        lots = [_lot(0, 1.0, 50000)]
        disposals = [_disposal(0, 0.5, 30000)]
        events, summary = match_lots(lots, disposals)
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        for row in rows:
            assert len(row) == 8, f"Expected 8 columns, got {len(row)}: {row}"


class TestCoinTrackerDateFormat:
    def test_date_converted_to_mm_dd_yyyy(self):
        events, summary = match_lots([_lot(0, 1.0, 50000, date="2024-01-15")], [])
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        assert rows[1][0] == "01/15/2024"

    def test_date_conversion_december(self):
        events, summary = match_lots([_lot(0, 1.0, 50000, date="2023-12-31")], [])
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        assert rows[1][0] == "12/31/2023"

    def test_empty_date_preserved(self):
        events, summary = match_lots([_lot(0, 1.0, 50000, date="")], [])
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        assert rows[1][0] == ""


class TestCoinTrackerWalletLabelInTag:
    def test_tag_contains_wallet_label(self):
        events, summary = match_lots([_lot(0, 1.0, 50000)], [])
        csv_text = generate_cointracker_csv(events, summary, wallet_label="Cold Storage")
        rows = _parse_csv(csv_text)
        assert rows[1][7] == "Cold Storage"

    def test_no_txid_in_tag(self):
        events, summary = match_lots([_lot(0, 1.0, 50000, txid="abc123def456")], [])
        csv_text = generate_cointracker_csv(events, summary, wallet_label="Vault")
        assert "abc123" not in csv_text


class TestCoinTrackerReceiveRow:
    def test_receive_populates_received_columns(self):
        events, summary = match_lots([_lot(0, 0.5, 25000)], [])
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        data_row = rows[1]
        assert data_row[1] == "0.5"          # Received Quantity
        assert data_row[2] == "BTC"           # Received Currency
        assert data_row[3] == ""              # Sent Quantity (blank)
        assert data_row[4] == ""              # Sent Currency (blank)

    def test_receive_no_negative_numbers(self):
        events, summary = match_lots([_lot(0, 1.0, 50000)], [])
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        for row in rows[1:]:
            for cell in row:
                if cell and cell.replace(".", "").replace("/", "").lstrip("-").isdigit():
                    assert not cell.startswith("-"), f"Negative number found: {cell}"


class TestCoinTrackerSendRow:
    def test_send_populates_sent_columns(self):
        lots = [_lot(0, 1.0, 50000)]
        disposals = [_disposal(0, 0.3, 18000)]
        events, summary = match_lots(lots, disposals)
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        send_row = [r for r in rows[1:] if r[3] != ""][0]  # Row with Sent Quantity
        assert send_row[1] == ""              # Received Quantity (blank)
        assert send_row[2] == ""              # Received Currency (blank)
        assert send_row[3] == "0.3"           # Sent Quantity
        assert send_row[4] == "BTC"           # Sent Currency


class TestCoinTrackerMultipleEvents:
    def test_row_count_matches_events(self):
        lots = [_lot(0, 1.0, 50000), _lot(1, 0.5, 30000)]
        disposals = [_disposal(0, 0.3, 18000)]
        events, summary = match_lots(lots, disposals)
        csv_text = generate_cointracker_csv(events, summary)
        rows = _parse_csv(csv_text)
        # 1 header + 2 receives + 1 send = 4 rows
        assert len(rows) == 4


# ===== Ghostfolio format tests =====

class TestGhostfolioHeaders:
    def test_header_row(self):
        events, summary = match_lots([_lot(0, 1.0, 50000)], [])
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        assert rows[0] == ["Date", "Symbol", "Type", "Quantity", "Unit Price", "Currency", "Fee", "Note"]

    def test_eight_columns_per_row(self):
        lots = [_lot(0, 1.0, 50000)]
        disposals = [_disposal(0, 0.5, 30000)]
        events, summary = match_lots(lots, disposals)
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        for row in rows:
            assert len(row) == 8


class TestGhostfolioDateFormat:
    def test_date_stays_iso_format(self):
        events, summary = match_lots([_lot(0, 1.0, 50000, date="2024-01-15")], [])
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        assert rows[1][0] == "2024-01-15"


class TestGhostfolioBuyRow:
    def test_receive_maps_to_buy(self):
        events, summary = match_lots([_lot(0, 1.0, 50000)], [])
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        assert rows[1][1] == "BTC"       # Symbol
        assert rows[1][2] == "BUY"       # Type
        assert rows[1][3] == "1.0"       # Quantity

    def test_buy_unit_price_is_acquisition_price(self):
        """BUY unit price = cost_basis_fiat / amount_btc."""
        events, summary = match_lots([_lot(0, 2.0, 100000)], [])
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        # $100,000 / 2.0 BTC = $50,000/BTC
        assert rows[1][4] == "50000.0"


class TestGhostfolioSellRow:
    def test_send_maps_to_sell(self):
        lots = [_lot(0, 1.0, 50000)]
        disposals = [_disposal(0, 0.5, 30000)]
        events, summary = match_lots(lots, disposals)
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        sell_rows = [r for r in rows[1:] if r[2] == "SELL"]
        assert len(sell_rows) == 1
        assert sell_rows[0][1] == "BTC"
        assert sell_rows[0][3] == "0.5"

    def test_sell_unit_price_is_proceeds_price(self):
        """SELL unit price = proceeds_fiat / amount_btc (NOT cost basis).

        This is the critical test: Ghostfolio needs the actual sale price,
        not what we originally paid for the BTC.
        """
        lots = [_lot(0, 1.0, 50000)]  # Bought at $50k/BTC
        disposals = [_disposal(0, 0.5, 35000)]  # Sold 0.5 BTC for $35k → $70k/BTC
        events, summary = match_lots(lots, disposals)
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        sell_rows = [r for r in rows[1:] if r[2] == "SELL"]
        # $35,000 / 0.5 BTC = $70,000/BTC (the sale price)
        assert sell_rows[0][4] == "70000.0"

    def test_sell_unit_price_not_cost_basis(self):
        """Ensure SELL unit price != cost basis per BTC."""
        lots = [_lot(0, 1.0, 40000)]  # Bought at $40k/BTC
        disposals = [_disposal(0, 1.0, 60000)]  # Sold at $60k/BTC
        events, summary = match_lots(lots, disposals)
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        sell_rows = [r for r in rows[1:] if r[2] == "SELL"]
        # Should be $60k (proceeds price), NOT $40k (cost basis price)
        assert sell_rows[0][4] == "60000.0"


class TestGhostfolioCurrency:
    def test_currency_from_summary(self):
        events, summary = match_lots([_lot(0, 1.0, 50000)], [])
        csv_text = generate_ghostfolio_csv(events, summary)
        rows = _parse_csv(csv_text)
        assert rows[1][5] == "USD"


class TestGhostfolioWalletLabelInNote:
    def test_wallet_label_in_note_column(self):
        events, summary = match_lots([_lot(0, 1.0, 50000)], [])
        csv_text = generate_ghostfolio_csv(events, summary, wallet_label="My Savings")
        rows = _parse_csv(csv_text)
        assert rows[1][7] == "My Savings"

    def test_no_txid_in_note_column(self):
        """Ensure txids are NOT leaked in the CSV — only wallet label."""
        events, summary = match_lots([_lot(0, 1.0, 50000, txid="abc123def456")], [])
        csv_text = generate_ghostfolio_csv(events, summary, wallet_label="Vault")
        rows = _parse_csv(csv_text)
        assert rows[1][7] == "Vault"
        assert "abc123" not in csv_text


# ===== Edge cases =====

class TestCSVEmptyEvents:
    def test_cointracker_header_only_when_no_events(self):
        """Empty events list should still produce valid CSV with header."""
        csv_text = generate_cointracker_csv([], {"currency": "USD"})
        rows = _parse_csv(csv_text)
        assert len(rows) == 1  # header only

    def test_ghostfolio_header_only_when_no_events(self):
        csv_text = generate_ghostfolio_csv([], {"currency": "USD"})
        rows = _parse_csv(csv_text)
        assert len(rows) == 1


class TestCSVSpecialCharacters:
    def test_label_with_special_chars_escaped(self):
        """Ensure wallet labels containing commas are properly CSV-escaped."""
        events, summary = match_lots([_lot(0, 1.0, 50000)], [])
        csv_text = generate_ghostfolio_csv(events, summary, wallet_label="My, Vault")
        rows = _parse_csv(csv_text)
        assert rows[1][7] == "My, Vault"  # csv module handles quoting


class TestCoinTrackerDateConversion:
    """Dedicated tests for the date conversion helper."""

    def test_standard_date(self):
        assert _convert_date_to_cointracker("2024-03-15") == "03/15/2024"

    def test_january_first(self):
        assert _convert_date_to_cointracker("2025-01-01") == "01/01/2025"

    def test_empty_string(self):
        assert _convert_date_to_cointracker("") == ""

    def test_none_passthrough(self):
        assert _convert_date_to_cointracker(None) is None

    def test_already_short_string(self):
        assert _convert_date_to_cointracker("N/A") == "N/A"
