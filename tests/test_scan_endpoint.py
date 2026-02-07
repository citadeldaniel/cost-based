"""Tests for the /api/wallets/<id>/scan endpoint — xpub storage and retrieval."""

import json
import os
import sys
import tempfile
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as app_module
from database import Database


@pytest.fixture
def test_db():
    """Create a fresh temporary SQLite database."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    db = Database(path)
    yield db
    os.unlink(path)


@pytest.fixture
def mock_electrs():
    """Mock electrs that returns empty history/balance for all addresses."""
    mock = MagicMock()
    mock.get_history.return_value = []
    mock.get_balance.return_value = {"confirmed": 0, "unconfirmed": 0}
    mock.get_transaction.return_value = None
    return mock


@pytest.fixture
def client(test_db, mock_electrs):
    """Flask test client with patched db and electrs."""
    app_module.app.config["TESTING"] = True
    original_db = app_module.db
    original_electrs = app_module.electrs
    app_module.db = test_db
    app_module.electrs = mock_electrs
    with app_module.app.test_client() as client:
        yield client
    app_module.db = original_db
    app_module.electrs = original_electrs


TEST_XPUB = (
    "zpub6rFR7y4Q2AijBEqTUquhVz398htDFrtymD9xYYfG1m4wAcvPhXNfE3EfH1r1ADqtfSdVCToUG868RvUUkgDKf31mGDtKsAYz2oz2AGutZYs"
)


class TestSingleSigScanFromMetadata:
    """Single-sig scan reads the xpub from stored metadata."""

    def test_scan_uses_stored_xpub(self, client, test_db):
        # Add wallet via API (stores xpub in metadata)
        resp = client.post("/api/wallets", json={"label": "Test", "xpub": TEST_XPUB})
        assert resp.status_code == 201
        wallet_id = resp.get_json()["id"]

        # Scan with empty body — should use stored xpub
        resp = client.post(f"/api/wallets/{wallet_id}/scan", json={})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["wallet_id"] == wallet_id
        assert data["wallet_type"] == "single"

    def test_metadata_contains_xpub(self, client, test_db):
        resp = client.post("/api/wallets", json={"label": "Test", "xpub": TEST_XPUB})
        wallet_id = resp.get_json()["id"]

        wallet = test_db.get_wallet(wallet_id)
        metadata = json.loads(wallet["metadata"])
        assert metadata["xpub"] == TEST_XPUB


class TestSingleSigScanFallback:
    """Single-sig scan falls back to xpub provided in request body."""

    def test_scan_accepts_xpub_in_body(self, client, test_db):
        # Add wallet directly in DB without metadata (simulates pre-update wallet)
        import hashlib
        xpub_hash = hashlib.sha256(TEST_XPUB.encode()).hexdigest()
        wallet_id = test_db.add_wallet("Legacy", xpub_hash, wallet_type="single")

        # Scan with xpub in body
        resp = client.post(f"/api/wallets/{wallet_id}/scan", json={"xpub": TEST_XPUB})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["wallet_id"] == wallet_id


class TestSingleSigScanNoXpub:
    """Single-sig scan returns an error when no xpub is available."""

    def test_scan_returns_error_without_xpub(self, client, test_db):
        # Add wallet directly in DB without metadata
        import hashlib
        xpub_hash = hashlib.sha256(TEST_XPUB.encode()).hexdigest()
        wallet_id = test_db.add_wallet("NoXpub", xpub_hash, wallet_type="single")

        # Scan with no xpub anywhere
        resp = client.post(f"/api/wallets/{wallet_id}/scan", json={})
        assert resp.status_code == 400
        assert "No xpub found" in resp.get_json()["error"]


class TestMultisigScanFromConfig:
    """Multisig scan still works from stored multisig_config."""

    def test_multisig_scan_uses_stored_config(self, client, test_db):
        # Two real xpubs for a 2-of-2 multisig
        xpub1 = "xpub6CUGRUonZSQ4TWtTMmzXdrXDtypWKiKrhko4egpiMZbpiaQL2jkwSB1icqYh2cfDfVxdx4df189oLKnC5fSwqPfgyP3hooxujYzAu3fDVmz"
        xpub2 = "xpub6ERApfZwUNrhLCkDtcHTcxd75RbzS1ed54G1LkBUHQVHQKqhMkhgbmJbZRkrgZw4koxb5JaHWkY4ALHY2grBGRjaDMzQLcgJvLJuZZvRcEL"

        multisig_config = {
            "m": 2,
            "n": 2,
            "xpubs": [xpub1, xpub2],
            "derivation_paths": ["m/48'/0'/0'/2'", "m/48'/0'/0'/2'"],
            "script_type": "p2wsh",
        }

        resp = client.post("/api/wallets", json={
            "label": "Multisig",
            "wallet_type": "multisig",
            "xpubs": [xpub1, xpub2],
            "required_sigs": 2,
            "derivation_paths": ["m/48'/0'/0'/2'", "m/48'/0'/0'/2'"],
            "script_type": "p2wsh",
        })
        assert resp.status_code == 201
        wallet_id = resp.get_json()["id"]

        # Scan with empty body — should use stored config
        resp = client.post(f"/api/wallets/{wallet_id}/scan", json={})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["wallet_type"] == "multisig"
