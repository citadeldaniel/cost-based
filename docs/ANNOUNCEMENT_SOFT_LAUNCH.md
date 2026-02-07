# Cost Based v0.5.0-beta — Soft Launch

**Self-hosted Bitcoin cost basis tracking for StartOS**

Hey everyone — I'm releasing Cost Based as a beta for the Citadel community. It's a StartOS service that calculates your Bitcoin capital gains/losses using your own node. No external connections, no third parties, no data leaves your server.

## What it does

- Import single-sig or multisig wallets via xpub or BSMS file
- Scan transactions using your local electrs
- Compute cost basis with HIFO, FIFO, or LIFO methods
- Export CSVs compatible with CoinTracker and Ghostfolio
- Web UI for managing everything

## Requirements

- StartOS with **electrs** and **mempool** installed and synced

## Installation

Install from [link TBD] or sideload the `.s9pk` package.

## What I'm looking for

This is a beta — I'm looking for feedback on:

- **Does it find all your transactions?** (especially multisig users)
- **Do the cost basis numbers look right?** (compare with your own records)
- **Any crashes or errors?** (check the service logs)
- **What's confusing in the UI?**

If you run into issues, please report them at [GitHub issues link TBD] or message me directly.

## Known limitations

- Price data depends on mempool — very old transactions may show $0 price
- Large wallets (1000+ transactions) may take several minutes to scan
- Unchained collaborative custody support is new and may need tuning for your setup

## Privacy

100% self-hosted. Your xpubs, transactions, and cost basis data never leave your server. All blockchain queries go to your own electrs, all price lookups go to your own mempool.

Thanks for testing!
