# Cost Based v0.5.0-beta — Start9 Test Checklist

## 1. Fresh Install
- [ ] Sideload `btc-xpub-cost-basis.s9pk`
- [ ] Service starts without errors
- [ ] Health check shows "healthy" (electrs + mempool both green)
- [ ] Web UI loads via Tor browser

## 2. Single-sig Wallet
- [ ] Add wallet with xpub — wallet appears in UI with correct label
- [ ] Created date displays correctly (not "Invalid Date")
- [ ] Scan finds expected transactions
- [ ] Last scanned date displays correctly after scan
- [ ] Cost basis computes with HIFO/FIFO/LIFO
- [ ] Export CoinTracker CSV — opens in spreadsheet, dates are MM/DD/YYYY, Tag column shows wallet label (no txids)
- [ ] Export Ghostfolio CSV — dates are YYYY-MM-DD, Note column shows wallet label (no txids)

## 3. Multisig Wallet (BSMS)
- [ ] Upload BSMS file — preview shows correct M-of-N and script type
- [ ] Add multisig wallet — wallet appears with "Multisig" type
- [ ] Scan finds expected transactions
- [ ] First derived address matches wallet software
- [ ] Cost basis computes correctly

## 4. Unchained Collaborative Custody
- [ ] Add Unchained vault via BSMS file
- [ ] Scan finds expected transactions
- [ ] Derived addresses match Unchained dashboard

## 5. Backup & Restore
- [ ] Create StartOS backup with wallets + transactions in the database
- [ ] Restore from backup
- [ ] Wallets and transactions still present after restore
- [ ] Scan and cost basis still work after restore

## 6. Upgrade from v0.4.2
- [ ] Install v0.4.2 first, add a wallet, scan it
- [ ] Upgrade to v0.5.0-beta
- [ ] Service starts cleanly
- [ ] Existing wallet and transactions preserved
- [ ] New features (BSMS upload, CSV export) work on upgraded instance

## 7. Rollback to v0.4.2
- [ ] Downgrade from v0.5.0-beta to v0.4.2
- [ ] Service starts cleanly
- [ ] Single-sig wallets still accessible (may need xpub in request body)

## 8. Edge Cases
- [ ] Add duplicate wallet — shows "already exists" error
- [ ] Add wallet with invalid xpub — shows clear error message
- [ ] Scan with electrs stopped — health check shows degraded, scan fails gracefully
- [ ] Large wallet scan (if available) — completes without timeout
