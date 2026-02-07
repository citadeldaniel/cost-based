"""
Mempool API client for fetching Bitcoin price data.
Designed to work with local mempool instance on Start9.
"""

import http.client
import json
import requests
from typing import Optional, Dict, Any
from datetime import datetime
from urllib.parse import urlparse
import time

from electrs_client import _socks5_connect


class MempoolClient:
    """Client for fetching Bitcoin price data from mempool instance."""

    def __init__(self, base_url: str = "http://mempool.embassy:8999", timeout: int = 10,
                 tor_proxy_host: str = "127.0.0.1", tor_proxy_port: int = 9050):
        """
        Initialize mempool client.

        Args:
            base_url: Base URL for mempool instance (default: Start9 internal)
            timeout: Request timeout in seconds
            tor_proxy_host: SOCKS5 proxy host for Tor
            tor_proxy_port: SOCKS5 proxy port for Tor
        """
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.verify_ssl = not base_url.rstrip('/').endswith('.local')
        parsed = urlparse(self.base_url)
        self.use_tor = parsed.hostname and parsed.hostname.endswith(".onion")
        self.tor_proxy_host = tor_proxy_host
        self.tor_proxy_port = tor_proxy_port

    def _get(self, endpoint: str) -> Any:
        """
        Make GET request to mempool API.

        Args:
            endpoint: API endpoint path

        Returns:
            JSON response
        """
        url = f"{self.base_url}/api{endpoint}"

        if self.use_tor:
            return self._get_via_tor(url)

        try:
            response = requests.get(url, timeout=self.timeout, verify=self.verify_ssl)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"Mempool API error: {e}")

    def _get_via_tor(self, url: str) -> Any:
        """Make GET request through Tor SOCKS5 proxy using stdlib http.client."""
        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port or 80
        path = parsed.path
        if parsed.query:
            path = f"{path}?{parsed.query}"

        sock = _socks5_connect(self.tor_proxy_host, self.tor_proxy_port,
                               host, port, self.timeout)
        try:
            conn = http.client.HTTPConnection(host, port, timeout=self.timeout)
            conn.sock = sock
            conn.request("GET", path, headers={"Host": host, "Connection": "close"})
            resp = conn.getresponse()
            body = resp.read()
            if resp.status >= 400:
                raise RuntimeError(f"Mempool API HTTP {resp.status}: {body[:200]}")
            return json.loads(body)
        finally:
            sock.close()
    
    def get_current_price(self, currency: str = "USD") -> float:
        """
        Get current Bitcoin price.
        
        Args:
            currency: Currency code (USD, EUR, etc.)
            
        Returns:
            Current price in specified currency
        """
        data = self._get("/v1/prices")
        return data.get(currency, 0.0)
    
    def get_historical_price(self, timestamp: int, currency: str = "USD") -> Optional[float]:
        """
        Get historical Bitcoin price at a specific timestamp.
        
        Args:
            timestamp: Unix timestamp
            currency: Currency code
            
        Returns:
            Price at that time, or None if not available
        """
        # Mempool API endpoint: /v1/historical-price?currency=USD&timestamp=1234567890
        endpoint = f"/v1/historical-price?currency={currency}&timestamp={timestamp}"
        try:
            data = self._get(endpoint)
            # Response format: {"prices": [{"USD": 50000}]}
            if "prices" in data and len(data["prices"]) > 0:
                return data["prices"][0].get(currency)
            return None
        except Exception as e:
            print(f"Warning: Could not fetch historical price for timestamp {timestamp}")
            return None
    
    def get_price_at_date(self, date_str: str, currency: str = "USD") -> Optional[float]:
        """
        Get Bitcoin price on a specific date.
        
        Args:
            date_str: Date string in format 'YYYY-MM-DD' or ISO format
            currency: Currency code
            
        Returns:
            Price on that date, or None if not available
        """
        # Parse date to timestamp
        try:
            if 'T' in date_str:
                # ISO format with time
                dt = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
            else:
                # Just date
                dt = datetime.strptime(date_str, '%Y-%m-%d')
            
            timestamp = int(dt.timestamp())
            return self.get_historical_price(timestamp, currency)
        except Exception as e:
            print(f"Warning: Could not parse date for price lookup")
            return None
    
    def get_block_height(self) -> int:
        """
        Get current block height.
        
        Returns:
            Current blockchain height
        """
        data = self._get("/blocks/tip/height")
        return int(data)
    
    def get_block_at_height(self, height: int) -> Dict[str, Any]:
        """
        Get block data at specific height.
        
        Args:
            height: Block height
            
        Returns:
            Block data dict
        """
        return self._get(f"/block-height/{height}")
    
    def health_check(self) -> bool:
        """
        Check if mempool API is accessible.
        
        Returns:
            True if healthy, False otherwise
        """
        try:
            self.get_block_height()
            return True
        except Exception:
            return False


class PriceCache:
    """Simple in-memory cache for price data to reduce API calls."""
    
    def __init__(self, mempool_client: MempoolClient):
        """
        Initialize price cache.
        
        Args:
            mempool_client: MempoolClient instance
        """
        self.client = mempool_client
        self.cache: Dict[str, float] = {}
    
    def get_price(self, timestamp: int, currency: str = "USD") -> Optional[float]:
        """
        Get price with caching.
        
        Args:
            timestamp: Unix timestamp
            currency: Currency code
            
        Returns:
            Price at that timestamp
        """
        cache_key = f"{timestamp}:{currency}"
        
        if cache_key in self.cache:
            return self.cache[cache_key]
        
        price = self.client.get_historical_price(timestamp, currency)
        
        if price is not None:
            self.cache[cache_key] = price
        
        return price
    
    def get_price_at_date(self, date_str: str, currency: str = "USD") -> Optional[float]:
        """
        Get price at date with caching.
        
        Args:
            date_str: Date string
            currency: Currency code
            
        Returns:
            Price at that date
        """
        # Parse to timestamp first for caching
        try:
            if 'T' in date_str:
                dt = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
            else:
                dt = datetime.strptime(date_str, '%Y-%m-%d')
            
            timestamp = int(dt.timestamp())
            return self.get_price(timestamp, currency)
        except Exception as e:
            print(f"Warning: Could not parse date for price lookup")
            return None
    
    def clear(self):
        """Clear the cache."""
        self.cache.clear()


def create_mempool_client_from_config(config: Optional[Dict[str, Any]] = None) -> MempoolClient:
    """
    Create a MempoolClient from configuration.
    
    Args:
        config: Configuration dict with keys: base_url, timeout
                If None, uses default Start9 configuration
                
    Returns:
        MempoolClient instance
    """
    if config is None:
        # Default Start9 internal configuration
        config = {
            "base_url": "http://mempool.embassy:8999",
            "timeout": 30
        }
    
    return MempoolClient(
        base_url=config.get("base_url"),
        timeout=config.get("timeout", 30)
    )


if __name__ == "__main__":
    # Test mempool client
    client = MempoolClient(base_url="http://mempool.embassy:8999")
    
    print("Testing mempool API connection...")
    
    try:
        if client.health_check():
            print("✓ Mempool API is accessible")
            
            # Get current price
            price = client.get_current_price("USD")
            print(f"✓ Current BTC price: ${price:,.2f}")
            
            # Get historical price
            test_date = "2024-01-01"
            historical = client.get_price_at_date(test_date, "USD")
            if historical:
                print(f"✓ BTC price on {test_date}: ${historical:,.2f}")
            else:
                print(f"✗ Could not fetch price for {test_date}")
        else:
            print("✗ Mempool API is not accessible")
    except Exception as e:
        print(f"✗ Error: {e}")
