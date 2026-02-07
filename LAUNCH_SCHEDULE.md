# BTC xPub Cost Basis - Launch Schedule

## Key Dates

| Milestone | Date |
|-----------|------|
| **Soft Launch** | Feb 12, 2026 |
| **Full Launch** | Mar 5, 2026 |

---

## Phase 1: Pre-Soft Launch (Feb 5-11) - This Week

### Days 1-2 (Feb 5-6): Testing
- [x] Run full test suite, fix failures — 151/151 passing
- [x] End-to-end testing: single-sig wallet flow on real StartOS — 2 txs found, cost basis verified (HIFO/FIFO/LIFO)
- [x] End-to-end testing: multisig wallet flow (BIP48 P2WSH) — 2-of-3 via BSMS, 1 tx, address derivation verified
- [ ] Test Unchained collaborative custody flow — manual test on StartOS only (private keys)
- [x] Verify CSV exports match CoinTracker/Ghostfolio specs — fixed date format + SELL unit price bugs
- [x] Test error handling (invalid xpubs, network failures) — 31 new tests

### Days 3-4 (Feb 7-8): Documentation
- [x] Create user-facing README with screenshots — README.md created (screenshots TBD from StartOS)
- [x] Update `instructions.md` for StartOS users — rewritten for current features
- [x] Write soft launch announcement post (Telegram/Matrix) — draft in docs/ANNOUNCEMENT_SOFT_LAUNCH.md
- [ ] Create quick-start video or GIF walkthrough
- [x] Bump version to 0.5.0-beta
- [x] Rebuild and verify `.s9pk` package — 58M, both architectures, verified by start-sdk

### Days 5-6 (Feb 9-10): Security Review
- [x] Verify xpub handling (hashing for dedup; raw xpub stored in metadata for scan) — audited
- [x] Verify no external API calls (local-only) — audited, 100% local confirmed
- [x] Review error messages (no sensitive data leaked) — sanitized health check, logs, print statements
- [ ] Test backup/restore functionality
- [ ] Deploy to personal StartOS for final validation
- [x] Prepare rollback plan (document v0.4.2 rollback steps) — docs/ROLLBACK_PLAN.md

### Day 7 (Feb 11): Launch Prep
- [ ] Final package verification
- [x] Prepare support tracking sheet/issue template — .github/ISSUE_TEMPLATE/ (bug, feature, scan)
- [x] Brief any co-maintainers on known issues — docs/KNOWN_ISSUES.md
- [x] Stage announcement for Feb 12 — draft ready in docs/

---

## Phase 2: Soft Launch (Feb 12)

### Morning (before announcement)
- [ ] Verify StartOS marketplace submission or direct download link
- [ ] Test package installation on clean StartOS instance
- [ ] Confirm electrs and mempool dependencies resolve correctly
- [ ] Verify health check endpoint responds correctly
- [ ] Have monitoring in place for error reports

### Announcement
- [ ] Post to Citadel Bitcoin community (Telegram/Matrix/Forum)
- [ ] Include: Purpose, features, installation steps, feedback channels
- [ ] Clearly label as "beta" / "soft launch"
- [ ] Set expectations: ~20-50 testers desired

### Day 1 Support
- [ ] Monitor community channels actively for 8+ hours
- [ ] Document all reported issues immediately
- [ ] Provide workarounds for any blocking issues
- [ ] Thank early testers publicly

---

## Phase 3: Feedback & Iteration (Feb 12-26)

| Period | Focus | Activities |
|--------|-------|------------|
| Feb 12-14 | Active Monitoring | Respond to all feedback within 2 hours; fix critical bugs same-day |
| Feb 15-16 | Bug Triage | Categorize issues: Critical/High/Medium/Low; create GitHub issues |
| Feb 17-19 | Bug Fixes Round 1 | Address critical and high-priority issues; release v0.5.1-beta |
| Feb 20-21 | UX Feedback Review | Analyze UI/UX feedback; plan improvements |
| Feb 22-24 | Bug Fixes Round 2 | Address medium issues; implement quick UX wins |
| Feb 25-26 | Stabilization | Release v0.5.2-beta; confirm all critical paths work |

### Anticipated Issue Categories
1. **Multisig derivation issues** - Different wallet software exports paths differently (Unchained vs Sparrow vs Coldcard)
2. **Price lookup failures** - Mempool historical data gaps, timezone/timestamp handling
3. **Large wallet scanning** - Timeouts on wallets with 1000+ transactions, gap limit tuning
4. **UI clarity** - Cost basis method explanation needed, transaction type confusion

---

## Phase 4: Full Launch Prep (Feb 27 - Mar 4)

### Days 1-2 (Feb 27-28): Feature Freeze & Testing
- [ ] Feature freeze: no new features, bug fixes only
- [ ] Full regression testing (all 151+ tests)
- [ ] Integration testing on multiple StartOS versions
- [ ] Performance testing: scan 100+ tx wallet
- [ ] Update version to 1.0.0

### Days 3-4 (Mar 1-2): Documentation Finalization
- [ ] Finalize README.md with full feature list
- [ ] Create CHANGELOG.md with all changes since initial release
- [ ] Write full user guide (PDF or markdown)
- [ ] Create FAQ document from soft launch questions
- [ ] Update `instructions.md` with v1.0 content
- [ ] Record 3-5 minute demo video

### Days 5-6 (Mar 3-4): Marketing & Announcements
- [ ] Write full launch announcement
- [ ] Create social media posts (Twitter/X, Nostr)
- [ ] Reach out to Bitcoin podcasts/newsletters
- [ ] Prepare StartOS marketplace listing description
- [ ] Coordinate with Start9 team (if applicable)
- [ ] Final package build and verification

---

## Phase 5: Full Launch (Mar 5)

### Pre-Launch (Morning)
- [ ] Final `.s9pk` package verification
- [ ] Upload to StartOS marketplace or release channel
- [ ] Verify download links work
- [ ] Confirm backup/restore works
- [ ] Have monitoring dashboard ready

### Launch
- [ ] Post announcement to all channels simultaneously:
  - Citadel Bitcoin community (primary)
  - Twitter/X
  - Nostr
  - Bitcoin subreddit (if appropriate)
  - StartOS community
- [ ] Pin announcement in community channels
- [ ] Share demo video

### Day 1 Support
- [ ] Monitor all channels for 12+ hours
- [ ] Have prepared responses for common questions
- [ ] Document any new issues

---

## Risk Register

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| Multisig derivation incompatibility | High | Medium | Extensive testing with multiple wallet types; clear docs on supported formats |
| Price data gaps for old transactions | Medium | Medium | Graceful fallback (show 0 price); document limitation |
| Large wallet timeout | Medium | Medium | Add progress indicator; document scanning time expectations |
| StartOS version incompatibility | High | Low | Test on multiple StartOS versions; specify minimum version |
| Database corruption on upgrade | Critical | Low | Thorough migration testing; backup before upgrade warning |

---

## Resource Requirements

- **Developer Time**: ~80-100 hours over 4 weeks
- **Testing Devices**: Minimum 2 StartOS instances (different hardware)
- **Test Wallets**: Real xpubs from various wallet software (Sparrow, Coldcard, Unchained test accounts)
- **Community Channels**: Access to Citadel community Telegram/Matrix

---

## Critical Files

| File | Purpose |
|------|---------|
| `manifest.yaml` | Version updates and release notes |
| `instructions.md` | User-facing documentation (needs expansion) |
| `app.py` | Main application (bug fixes) |
| `xpub_derivation.py` | Multisig derivation (compatibility fixes) |
| `tests/test_multisig.py` | Add tests for new wallet formats |
