# Cost Based

**Self-hosted Bitcoin cost basis tracker for [StartOS](https://start9.com)**

Track your Bitcoin capital gains and losses using your own node. No external connections, no third-party APIs, no data leaves your server.

## Features

- **Single-sig and multisig wallets** — Import via xpub/zpub/ypub or BSMS file upload
- **HIFO / FIFO / LIFO** — Choose your cost basis accounting method
- **CSV export** — CoinTracker and Ghostfolio compatible formats
- **100% private** — Powered entirely by your local electrs and mempool instances
- **Web UI** — Clean interface for managing wallets, scanning, and viewing reports

## How It Works

1. Add a wallet by pasting your extended public key (xpub) or uploading a BSMS file
2. Scan to derive addresses and fetch transaction history from your local electrs
3. Compute cost basis using historical prices from your local mempool
4. Export CSV for tax reporting (CoinTracker or Ghostfolio format)

## Supported Wallet Types

| Type | Standards | Script Types |
|------|-----------|--------------|
| Single-sig | BIP84, BIP49, BIP44 | P2WPKH (bech32), P2SH-P2WPKH, P2PKH |
| Multisig | BIP48, BIP45, BIP67 | P2WSH (native segwit), P2SH-P2WSH, P2SH |
| BSMS import | Bitcoin Secure Multisig Setup 1.0 | Auto-detected from descriptor |

Tested with: Sparrow, Nunchuk, Coldcard, Unchained (collaborative custody).

## Requirements

- **StartOS** server with:
  - **electrs** (>=0.9.13) — blockchain indexer
  - **mempool** (>=2.5.0) — price data and block explorer

## Installation

Install from the StartOS marketplace or sideload the `.s9pk` package.

Once installed, ensure electrs and mempool are running and fully synced. Cost Based will connect to them automatically via internal StartOS networking.

## Cost Basis Methods

| Method | Strategy | Best For |
|--------|----------|----------|
| **HIFO** | Sells highest-cost lots first | Minimizing current-year tax liability |
| **FIFO** | Sells oldest lots first | Most common regulatory default |
| **LIFO** | Sells newest lots first | When recent purchases had higher cost |

## Privacy Model

- All computation runs locally on your StartOS server
- Transaction data fetched from your own electrs (connected to your Bitcoin Core)
- Price data fetched from your own mempool instance
- No external API calls, no CDN resources, no analytics
- Database stored on encrypted StartOS volume
- Xpubs stored locally for rescanning; SHA256 hash used for deduplication

## Development

```bash
# Clone and set up
git clone https://github.com/citadeldaniel/btc-xpub-cost-basis.git
cd btc-xpub-cost-basis
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run tests (151 tests)
python -m pytest tests/ -v

# Run locally (dev mode)
python app.py
```

## Configuration

Set via StartOS config page or environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `DEFAULT_CURRENCY` | `USD` | Fiat currency for price lookups |
| `GAP_LIMIT` | `20` | Consecutive unused addresses before scan stops |
| `COST_BASIS_METHOD` | `HIFO` | Default cost basis method |
| `ELECTRS_HOST` | `electrs.embassy` | Electrs hostname |
| `MEMPOOL_URL` | `http://mempool.embassy:8080` | Mempool base URL |

## License

MIT
