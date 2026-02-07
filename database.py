"""
Database models and schema for Bitcoin cost basis calculator.
Uses SQLite for storing wallet data, transactions, and price cache.
"""

import sqlite3
from typing import List, Dict, Any, Optional
from datetime import datetime
import json
from contextlib import contextmanager


class Database:
    """SQLite database manager for cost basis calculator."""
    
    def __init__(self, db_path: str = "cost_basis.db"):
        """
        Initialize database connection.
        
        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self.init_db()
    
    @contextmanager
    def get_connection(self):
        """Context manager for database connections."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    
    def init_db(self):
        """Initialize database schema."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Wallets table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS wallets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT NOT NULL,
                    xpub_hash TEXT UNIQUE NOT NULL,
                    network TEXT DEFAULT 'mainnet',
                    wallet_type TEXT DEFAULT 'single',
                    multisig_config TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_scanned TIMESTAMP,
                    metadata TEXT
                )
            """)

            # Migration: Add wallet_type and multisig_config columns if they don't exist
            # Use try/except for robustness - ALTER TABLE fails if column exists
            try:
                cursor.execute("ALTER TABLE wallets ADD COLUMN wallet_type TEXT DEFAULT 'single'")
            except sqlite3.OperationalError:
                pass  # Column already exists
            try:
                cursor.execute("ALTER TABLE wallets ADD COLUMN multisig_config TEXT")
            except sqlite3.OperationalError:
                pass  # Column already exists
            
            # Addresses table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS addresses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    wallet_id INTEGER NOT NULL,
                    address TEXT NOT NULL,
                    derivation_path TEXT NOT NULL,
                    change_index INTEGER NOT NULL,
                    address_index INTEGER NOT NULL,
                    used BOOLEAN DEFAULT 0,
                    balance_confirmed INTEGER DEFAULT 0,
                    balance_unconfirmed INTEGER DEFAULT 0,
                    FOREIGN KEY (wallet_id) REFERENCES wallets(id),
                    UNIQUE(wallet_id, derivation_path)
                )
            """)
            
            # Transactions table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    wallet_id INTEGER NOT NULL,
                    txid TEXT NOT NULL,
                    block_height INTEGER,
                    timestamp INTEGER,
                    tx_type TEXT,
                    amount_btc REAL,
                    fee_btc REAL,
                    confirmations INTEGER DEFAULT 0,
                    raw_data TEXT,
                    FOREIGN KEY (wallet_id) REFERENCES wallets(id),
                    UNIQUE(wallet_id, txid)
                )
            """)
            
            # Transaction inputs/outputs for detailed tracking
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tx_inputs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    transaction_id INTEGER NOT NULL,
                    prev_txid TEXT,
                    prev_vout INTEGER,
                    address TEXT,
                    amount_btc REAL,
                    FOREIGN KEY (transaction_id) REFERENCES transactions(id)
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tx_outputs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    transaction_id INTEGER NOT NULL,
                    vout INTEGER NOT NULL,
                    address TEXT,
                    amount_btc REAL,
                    spent BOOLEAN DEFAULT 0,
                    FOREIGN KEY (transaction_id) REFERENCES transactions(id)
                )
            """)
            
            # Price cache table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS price_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp INTEGER NOT NULL,
                    currency TEXT NOT NULL,
                    price REAL NOT NULL,
                    cached_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(timestamp, currency)
                )
            """)
            
            # Cost basis lots table (for HIFO tracking)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS cost_lots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    wallet_id INTEGER NOT NULL,
                    txid TEXT NOT NULL,
                    timestamp INTEGER NOT NULL,
                    amount_btc REAL NOT NULL,
                    remaining_btc REAL NOT NULL,
                    cost_basis_fiat REAL NOT NULL,
                    currency TEXT DEFAULT 'USD',
                    acquisition_date TEXT,
                    FOREIGN KEY (wallet_id) REFERENCES wallets(id)
                )
            """)
            
            # Create indexes for performance
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_addresses_wallet ON addresses(wallet_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_wallet ON transactions(wallet_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_txid ON transactions(txid)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_price_cache_lookup ON price_cache(timestamp, currency)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_cost_lots_wallet ON cost_lots(wallet_id)")
    
    # Wallet operations
    
    def add_wallet(self, label: str, xpub_hash: str, network: str = "mainnet",
                   wallet_type: str = "single", multisig_config: Optional[Dict] = None,
                   metadata: Optional[Dict] = None) -> int:
        """
        Add a new wallet to the database.

        Args:
            label: Human-readable wallet label
            xpub_hash: Hash of the xpub(s) for deduplication
            network: 'mainnet' or 'testnet'
            wallet_type: 'single' for single-sig or 'multisig' for multisig
            multisig_config: Dict with 'm', 'n', and 'xpubs' keys for multisig wallets
            metadata: Optional additional metadata

        Returns:
            The new wallet ID
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO wallets (label, xpub_hash, network, wallet_type, multisig_config, metadata)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (label, xpub_hash, network, wallet_type,
                  json.dumps(multisig_config) if multisig_config else None,
                  json.dumps(metadata) if metadata else None))
            return cursor.lastrowid
    
    def get_wallet(self, wallet_id: int) -> Optional[Dict[str, Any]]:
        """Get wallet by ID."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM wallets WHERE id = ?", (wallet_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_wallet_by_hash(self, xpub_hash: str) -> Optional[Dict[str, Any]]:
        """Get wallet by xpub hash."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM wallets WHERE xpub_hash = ?", (xpub_hash,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def list_wallets(self) -> List[Dict[str, Any]]:
        """List all wallets."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM wallets ORDER BY created_at DESC")
            return [dict(row) for row in cursor.fetchall()]
    
    def delete_wallet(self, wallet_id: int):
        """Delete a wallet and all associated data."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            # Delete in order due to foreign key constraints
            cursor.execute("DELETE FROM tx_inputs WHERE transaction_id IN (SELECT id FROM transactions WHERE wallet_id = ?)", (wallet_id,))
            cursor.execute("DELETE FROM tx_outputs WHERE transaction_id IN (SELECT id FROM transactions WHERE wallet_id = ?)", (wallet_id,))
            cursor.execute("DELETE FROM transactions WHERE wallet_id = ?", (wallet_id,))
            cursor.execute("DELETE FROM addresses WHERE wallet_id = ?", (wallet_id,))
            cursor.execute("DELETE FROM cost_lots WHERE wallet_id = ?", (wallet_id,))
            cursor.execute("DELETE FROM wallets WHERE id = ?", (wallet_id,))
    
    def update_wallet_scan_time(self, wallet_id: int):
        """Update last scanned timestamp for a wallet."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE wallets SET last_scanned = CURRENT_TIMESTAMP WHERE id = ?
            """, (wallet_id,))
    
    # Address operations
    
    def add_address(self, wallet_id: int, address: str, derivation_path: str, 
                    change_index: int, address_index: int) -> int:
        """Add a new address."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR IGNORE INTO addresses 
                (wallet_id, address, derivation_path, change_index, address_index)
                VALUES (?, ?, ?, ?, ?)
            """, (wallet_id, address, derivation_path, change_index, address_index))
            return cursor.lastrowid
    
    def update_address_status(self, address: str, used: bool, balance_confirmed: int, balance_unconfirmed: int):
        """Update address usage status and balance."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE addresses 
                SET used = ?, balance_confirmed = ?, balance_unconfirmed = ?
                WHERE address = ?
            """, (used, balance_confirmed, balance_unconfirmed, address))
    
    def get_addresses(self, wallet_id: int) -> List[Dict[str, Any]]:
        """Get all addresses for a wallet."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM addresses WHERE wallet_id = ? ORDER BY change_index, address_index
            """, (wallet_id,))
            return [dict(row) for row in cursor.fetchall()]
    
    # Transaction operations
    
    def add_transaction(self, wallet_id: int, txid: str, block_height: Optional[int],
                       timestamp: Optional[int], tx_type: str, amount_btc: float,
                       raw_data: Optional[Dict] = None) -> int:
        """Add a new transaction."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR IGNORE INTO transactions
                (wallet_id, txid, block_height, timestamp, tx_type, amount_btc, raw_data)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (wallet_id, txid, block_height, timestamp, tx_type, amount_btc,
                  json.dumps(raw_data) if raw_data else None))
            return cursor.lastrowid
    
    def get_transactions(self, wallet_id: int) -> List[Dict[str, Any]]:
        """Get all transactions for a wallet."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM transactions WHERE wallet_id = ? ORDER BY timestamp ASC, id ASC
            """, (wallet_id,))
            return [dict(row) for row in cursor.fetchall()]
    
    # Price cache operations
    
    def cache_price(self, timestamp: int, currency: str, price: float):
        """Cache a price data point."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO price_cache (timestamp, currency, price)
                VALUES (?, ?, ?)
            """, (timestamp, currency, price))
    
    def get_cached_price(self, timestamp: int, currency: str) -> Optional[float]:
        """Get cached price for a timestamp."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT price FROM price_cache WHERE timestamp = ? AND currency = ?
            """, (timestamp, currency))
            row = cursor.fetchone()
            return row['price'] if row else None
    
    def clear_price_cache(self):
        """Clear all cached prices."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM price_cache")

    # Enrichment support operations

    def get_wallet_address_set(self, wallet_id: int) -> set:
        """Return set of all address strings for a wallet."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT address FROM addresses WHERE wallet_id = ?", (wallet_id,))
            return {row['address'] for row in cursor.fetchall()}

    def get_transaction_by_txid(self, wallet_id: int, txid: str) -> Optional[Dict[str, Any]]:
        """Return transaction row by wallet_id and txid."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM transactions WHERE wallet_id = ? AND txid = ?",
                (wallet_id, txid)
            )
            row = cursor.fetchone()
            return dict(row) if row else None

    def update_transaction_details(self, transaction_id: int, timestamp: Optional[int],
                                   tx_type: str, amount_btc: float, fee_btc: float,
                                   confirmations: int, raw_data: Optional[Dict] = None):
        """Update an existing transaction row with enriched data."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE transactions
                SET timestamp = ?, tx_type = ?, amount_btc = ?, fee_btc = ?,
                    confirmations = ?, raw_data = ?
                WHERE id = ?
            """, (timestamp, tx_type, amount_btc, fee_btc, confirmations,
                  json.dumps(raw_data) if raw_data else None, transaction_id))

    def add_tx_input(self, transaction_id: int, prev_txid: Optional[str],
                     prev_vout: Optional[int], address: Optional[str],
                     amount_btc: Optional[float]) -> int:
        """Insert a row into tx_inputs."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO tx_inputs (transaction_id, prev_txid, prev_vout, address, amount_btc)
                VALUES (?, ?, ?, ?, ?)
            """, (transaction_id, prev_txid, prev_vout, address, amount_btc))
            return cursor.lastrowid

    def add_tx_output(self, transaction_id: int, vout: int,
                      address: Optional[str], amount_btc: Optional[float]) -> int:
        """Insert a row into tx_outputs."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO tx_outputs (transaction_id, vout, address, amount_btc)
                VALUES (?, ?, ?, ?)
            """, (transaction_id, vout, address, amount_btc))
            return cursor.lastrowid

    def clear_tx_io(self, transaction_id: int):
        """Delete existing inputs/outputs for a transaction (safe re-enrichment)."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM tx_inputs WHERE transaction_id = ?", (transaction_id,))
            cursor.execute("DELETE FROM tx_outputs WHERE transaction_id = ?", (transaction_id,))


if __name__ == "__main__":
    # Test database initialization
    db = Database("test_cost_basis.db")
    
    print("Database initialized successfully")
    print(f"Database file: {db.db_path}")
    
    # Test wallet operations
    wallet_id = db.add_wallet("Test Wallet", "hash123", "mainnet")
    print(f"Added wallet with ID: {wallet_id}")
    
    wallets = db.list_wallets()
    print(f"Total wallets: {len(wallets)}")
