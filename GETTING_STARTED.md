# Bitcoin Cost Basis Calculator - Getting Started

## What You Have Now

I've created the core components for your Bitcoin cost basis calculator:

### 1. **xpub_derivation.py** - Address Derivation
- Derives Bitcoin addresses from xpub/ypub/zpub
- Supports BIP44/49/84 (legacy, P2SH-segwit, native segwit)
- Handles both receiving (m/0/x) and change (m/1/x) addresses

### 2. **electrs_client.py** - Electrs Integration
- Connects to your electrs instance
- Queries transaction history by address
- Scans multiple addresses with gap limit support
- Based on your existing `electrs_test.py`

### 3. **mempool_client.py** - Price Data
- Fetches current and historical Bitcoin prices
- Uses your local mempool instance (100% private)
- Includes price caching to reduce API calls

### 4. **database.py** - SQLite Storage
- Stores wallets, addresses, transactions
- Caches price data
- Tracks cost basis lots for HIFO

### 5. **app_updated.py** - Flask API
- Integrates all components
- Provides REST endpoints for wallet scanning and cost basis calculation
- Currently has placeholder logic that needs to be replaced with real data

## Next Steps to Get It Working

### Step 1: Install Dependencies
```bash
cd /home/citadel/btc-xpub-cost-basis/
pip install -r requirements.txt --break-system-packages
```

### Step 2: Copy Files to Your Project
Copy these new files into your project directory:
- `xpub_derivation.py`
- `electrs_client.py`
- `mempool_client.py`
- `database.py`
- `requirements.txt`

### Step 3: Configure for Your Start9 Setup

Edit `app_updated.py` and update the `init_clients()` function with your actual electrs and mempool addresses:

```python
electrs_config = {
    "host": "YOUR_ELECTRS_ONION_OR_INTERNAL_ADDRESS",
    "port": 50001,
    "timeout": 30.0,
    "use_tor": True  # Set to True if using .onion
}

mempool_config = {
    "base_url": "http://YOUR_MEMPOOL_ADDRESS:8999",
    "timeout": 30
}
```

### Step 4: Test Individual Components

**Test address derivation:**
```bash
python xpub_derivation.py
```

**Test electrs connection:**
```bash
python electrs_client.py
```

**Test mempool connection:**
```bash
python mempool_client.py
```

**Test database:**
```bash
python database.py
```

### Step 5: Key Integration Tasks

These are the main pieces that need to be connected:

1. **Complete the scan-wallet endpoint** in `app_updated.py`:
   - Currently derives addresses ✓
   - Scans with electrs ✓
   - TODO: Fetch full transaction details
   - TODO: Get prices for each transaction from mempool
   - TODO: Build Lot and Disposal objects from transaction data

2. **Update the cost-basis endpoint**:
   - Remove the placeholder example_lots and example_disposals
   - Load real transaction data from database or fresh scan
   - Match receives to prices from mempool
   - Calculate HIFO matching with real data

3. **Add transaction detail parsing**:
   - Parse electrs transaction response
   - Determine if transaction is incoming or outgoing
   - Calculate amounts accurately
   - Handle fees

### Step 6: Test End-to-End

Once integrated, test with a real xpub:

```bash
curl -X POST http://localhost:5000/scan-wallet \
  -H "Content-Type: application/json" \
  -d '{
    "xpub": "your_test_xpub_here",
    "gap_limit": 20,
    "save": true
  }'
```

Then calculate cost basis:

```bash
curl -X POST http://localhost:5000/cost-basis \
  -H "Content-Type: application/json" \
  -d '{
    "xpub": "your_test_xpub_here",
    "method": "HIFO",
    "currency": "USD"
  }'
```

## Important Notes

### Privacy
- All components are designed to work with your local Start9 services
- No external API calls (except to your own mempool instance)
- xpub is hashed before storage
- Consider adding option to NOT save xpub at all

### Performance
- Address derivation requires `coincurve` library
- If you get import errors, make sure to install: `pip install coincurve --break-system-packages`
- SQLite caching will make repeat scans much faster

### Next Phase Tasks
1. Connect electrs transaction details to price data
2. Build complete transaction history from electrs responses
3. Classify transactions (receive vs spend)
4. Calculate cost basis for each spend using HIFO
5. Add export functionality (CSV, PDF)
6. Build web UI for easier interaction

## Questions?

Let me know if you need help with:
- Debugging any component
- Understanding the transaction flow
- Building the UI
- Packaging for Start9
- Anything else!
