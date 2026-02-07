# Known Issues & Quirks — v0.5.0-beta

For co-maintainers and support. Last updated: Feb 6, 2026.

## Likely User Reports

### 1. Price shows $0 for old transactions

**Cause:** Mempool's historical price API doesn't have data for all dates, especially pre-2013.

**Workaround:** None — the transaction still appears with $0 cost basis. Users can manually track those lots externally.

**Impact:** Cost basis will be understated for affected transactions (which actually benefits the user tax-wise, since it increases realized gains — warn them).

### 2. Large wallet scans are slow

**Cause:** Each address is queried sequentially via electrs over Tor. A wallet with 500+ used addresses can take 5-10 minutes.

**Workaround:** Be patient. The scan does complete — there's no timeout on the server side, but the HTTP request may time out on the client. If it does, the transactions discovered so far are already saved. Rescan will pick up where it left off (existing txids are skipped).

**Future fix:** Add progress indicator / background scan with polling.

### 3. Multisig derivation mismatch with some wallet software

**Cause:** Different wallets export xpubs at different derivation depths. Some export at the account level (`m/48'/0'/0'/2'`), others include the change level (`m/48'/0'/0'/2'/0`). The app auto-detects this, but edge cases may exist.

**Symptoms:** Scan finds 0 transactions, or the derived addresses don't match what the user sees in their wallet software.

**Diagnosis:** Ask the user for their first receive address and compare it with what the app derives. Check derivation paths in the stored multisig_config.

**Workaround:** BSMS file import is the most reliable path. If manual entry, ask the user to verify their derivation path depth.

### 4. Unchained collaborative custody

**Status:** Supported but lightly tested. Unchained uses a 2-of-3 P2WSH setup with their own key server. The BSMS import path should work, but we haven't validated against a wide range of Unchained vaults.

**Known gap:** Unchained's key rotation (if they rotate their key) is not handled — the old descriptor would stop finding new transactions.

### 5. ~~`datetime.utcfromtimestamp()` deprecation warning~~ — FIXED in v0.5.0-beta

Replaced with `datetime.fromtimestamp(ts, timezone.utc)` in `app.py`.

## Architecture Notes

### Database

- SQLite, single file at the StartOS data volume path
- Schema auto-migrates on startup via `ALTER TABLE ... ADD COLUMN` with try/except
- v0.5.0-beta is backwards-compatible with v0.4.x databases (see docs/ROLLBACK_PLAN.md)

### xpub Storage

- **Single-sig:** Raw xpub stored in `wallets.metadata` JSON (for rescanning without user re-entry). SHA256 hash in `xpub_hash` for dedup.
- **Multisig:** xpubs stored in `wallets.multisig_config` JSON along with M, N, derivation paths, and script type.
- xpubs are never logged or exposed in error messages (sanitized in v0.5.0-beta).

### CSV Export

- Runs entirely client-side in JavaScript (no backend endpoint). The browser generates and downloads the CSV from the cost basis data already in the page.
- CoinTracker format uses MM/DD/YYYY dates. Ghostfolio uses YYYY-MM-DD.
- Ghostfolio SELL rows use proceeds price (not cost basis price) per the spec.

### Network

- 100% local. Electrs via raw TCP (port 50001). Mempool via HTTP (port 8080).
- On StartOS, connections go through Tor to .onion addresses for electrs and mempool.
- No outbound internet calls. Verified by security audit.

## Test Coverage

- 151 tests: unit tests, integration tests, CSV export verification, error handling
- Run with: `venv/bin/python -m pytest tests/ -v`
- E2E verified on real StartOS: single-sig (2 txs) and multisig 2-of-3 P2WSH via BSMS (1 tx)

## Support Escalation

If a user reports an issue you can't diagnose:
1. Ask for service logs (Settings > Logs in StartOS)
2. Ask for their wallet type, software, and script type
3. Ask them to verify their xpub/first address in their wallet software
4. Check if electrs and mempool are fully synced (`GET /api/health`)
5. File a GitHub issue with the scan_issue template
