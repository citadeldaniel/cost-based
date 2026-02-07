# Cost Based — Instructions

## Overview

Cost Based is a self-hosted Bitcoin cost basis tracker for StartOS. It connects to your local electrs and mempool services to scan wallet transactions and calculate capital gains/losses — with zero external connections.

## Getting Started

1. Ensure **electrs** and **mempool** are installed, configured, and running on your StartOS server.
2. Start this service. It will automatically connect to electrs and mempool using internal StartOS networking.
3. Open the web UI from the service page.

## Adding a Wallet

### Single-sig (BIP84/49/44)

1. Open the web UI and click **Add Wallet**.
2. Enter a label and paste your xpub (or zpub/ypub).
3. Click **Add** — the xpub is stored locally for scanning.

### Multisig (BIP48 P2WSH / BIP45 P2SH)

**Option A — BSMS file upload (recommended):**
1. Export a `.bsms` file from your wallet software (Sparrow, Nunchuk, etc.).
2. In the web UI, select **Multisig**, then upload the BSMS file.
3. Review the parsed configuration (M-of-N, script type) and click **Add**.

**Option B — Manual entry:**
1. Select **Multisig** and enter each xpub, the required signatures (M), and derivation paths.

## Scanning Transactions

Click **Scan** on a wallet card. The app will:
- Derive receive and change addresses from your xpub(s)
- Query electrs for transaction history on each address
- Enrich transactions with full input/output details
- Stop at the gap limit (default: 20 consecutive unused addresses)

Scanning may take a few minutes for wallets with many transactions.

## Computing Cost Basis

Click **Cost Basis** on a wallet card. Choose a method:

| Method | Description |
|--------|-------------|
| **HIFO** | Highest-In, First-Out — minimizes taxable gains by using highest-cost lots first |
| **FIFO** | First-In, First-Out — uses oldest lots first (most common for tax reporting) |
| **LIFO** | Last-In, First-Out — uses newest lots first |

The report shows:
- Current holdings with unrealized gain/loss
- Realized gains summary
- Per-transaction breakdown with cost basis, proceeds, and gain/loss

## Exporting CSV

After computing cost basis, use the export buttons:

- **CoinTracker CSV** — `Date,Received Quantity,Received Currency,Sent Quantity,Sent Currency,Fee Amount,Fee Currency,Tag`
- **Ghostfolio CSV** — `Date,Symbol,Type,Quantity,Unit Price,Currency,Fee,Note`

Files download directly from your browser. No data leaves your server.

## Configuration

Configure via the StartOS service config page:

| Setting | Default | Description |
|---------|---------|-------------|
| Currency | USD | Fiat currency for price lookups |
| Gap Limit | 20 | Consecutive unused addresses before stopping scan |
| Cost Basis Method | HIFO | Default method for cost basis calculations |

## Data & Privacy

- All data is stored in a local SQLite database on your StartOS server.
- Xpubs are stored in the database for rescanning (SHA256 hash used for deduplication).
- All network traffic stays local: electrs for blockchain data, mempool for price data.
- No external API calls, no analytics, no CDN resources.
- Backups include the full database and will survive service restarts and updates.

## API Endpoints

The web UI uses these REST endpoints, which are also available directly:

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Health check (electrs + mempool connectivity) |
| GET | `/api/wallets` | List all tracked wallets |
| POST | `/api/wallets` | Add a wallet |
| DELETE | `/api/wallets/<id>` | Delete a wallet and all associated data |
| POST | `/api/wallets/<id>/scan` | Scan wallet transactions |
| GET | `/api/wallets/<id>/transactions` | Get stored transactions |
| POST | `/api/wallets/<id>/cost-basis` | Compute cost basis (accepts `method` and `currency`) |
| GET | `/api/price/<timestamp>` | Get historical BTC price |
| POST | `/api/parse-bsms` | Preview a BSMS file without adding a wallet |

## Troubleshooting

- **Health check shows "degraded"**: Ensure electrs and mempool services are running and fully synced.
- **Scan finds 0 transactions**: Verify the xpub is correct and the wallet has on-chain activity. Try increasing the gap limit.
- **Price shows $0**: Mempool may not have price data for very old transactions. The transaction will still appear with a $0 cost basis.
- **Multisig addresses don't match**: Ensure derivation paths and script type match your wallet software. Use the BSMS upload for best compatibility.
