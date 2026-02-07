# Rollback Plan: v0.5.0-beta to v0.4.2

## When to roll back

Roll back if any of these occur during soft launch:
- Database corruption or data loss
- Service fails to start after update
- Critical security issue discovered
- Transactions being classified incorrectly (wrong cost basis numbers)

## Database compatibility

**v0.5.0-beta is backwards-compatible with v0.4.x databases.** The schema has not changed since v0.4.0. The `wallets` table gained `wallet_type`, `multisig_config`, and `metadata` columns in v0.4.0, and those columns are added via `ALTER TABLE ... ADD COLUMN` with safe `try/except` on startup.

Rolling back to v0.4.2 will work with an existing database — the extra columns will be ignored by older code. However:
- Wallets created with v0.5.0 multisig features won't be usable in v0.4.2
- Xpubs stored in `metadata` (v0.4.4+) won't be read by v0.4.2 scan endpoint — users would need to provide xpub in the request body

## Rollback steps

### Option A: StartOS rollback (preferred)

1. Stop the Cost Based service
2. Create a backup via StartOS (Settings > Create Backup)
3. Downgrade to v0.4.2 package:
   - If installed from marketplace: install the older version
   - If sideloaded: sideload the v0.4.2 `.s9pk` file
4. Start the service
5. Verify health check: `GET /api/health` returns `"status": "healthy"`
6. Verify existing wallets are accessible: `GET /api/wallets`

### Option B: Manual database restore

If the database is corrupted:

1. Stop the service
2. Restore from the most recent StartOS backup
3. Downgrade to v0.4.2 if needed
4. Start the service and verify

## What users lose on rollback

- Any wallets added as multisig (v0.4.0+ feature) will still exist in the DB but won't scan correctly in v0.4.2
- Single-sig wallets will work but require xpub in the scan request body (v0.4.2 didn't read from metadata)
- CSV export bug fixes (Ghostfolio SELL price, CoinTracker date format) will revert

## Prevention

Before deploying v0.5.0-beta to the community:
1. Test on a personal StartOS instance first
2. Verify backup/restore cycle works
3. Confirm the service starts cleanly after a fresh install
4. Confirm the service starts cleanly after an upgrade from v0.4.2
