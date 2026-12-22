"""Public spot market data feed using Python standard library only.

Sources:
- Gate.io Spot API v4 (tickers & multi-timeframe candlesticks)
- CoinGecko Markets API (optional best-effort market cap enrichment)
"""

from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List

GATE_BASE_URL = "https://api.gateio.ws/api/v4/spot"
COINGECKO_MARKETS_URL = (
    "https://api.coingecko.com/api/v3/coins/markets"
    "?vs_currency=usd&order=market_cap_desc&per_page=250&page=1&sparkline=false"
)

STABLECOIN_SYMBOLS = {
    "USDC", "FDUSD", "DAI", "TUSD", "BUSD", "USDE", "PYUSD", "USDD",
    "RLUSD", "USD1", "EUR", "EURC", "USDP", "GUSD", "FRAX", "CRVUSD",
    "AUSD", "USDS", "USDT", "USD0", "USTC", "PAXG", "XAUT", "USYC",
}
LEVERAGED_SUFFIXES = ("3L", "3S", "5L", "5S", "2L", "2S", "4L", "4S")

_SSL_CTX = ssl.create_default_context()
_HEADERS = {
    "User-Agent": "crypto-quant-screener/1.0",
    "Accept": "application/json",
}


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _http_get_json(url: str, timeout: float = 12.0, retries: int = 2) -> Any:
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=_HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"GET failed for {url}: {last_err}")


def fetch_gateio_usdt_universe(
    min_quote_vol_usd: float = 3_000_000.0,
    max_pairs: int = 110,
) -> List[Dict[str, Any]]:
    """Return top liquid *_USDT spot pairs from Gate.io sorted by 24H quote volume."""
    raw = _http_get_json(f"{GATE_BASE_URL}/tickers", timeout=15.0)
    if not isinstance(raw, list):
        return []

    filtered: List[Dict[str, Any]] = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        pair = str(row.get("currency_pair") or "").upper()
        if not pair.endswith("_USDT"):
            continue
        symbol = pair[:-5]
        if not symbol or symbol in STABLECOIN_SYMBOLS:
            continue
        if any(symbol.endswith(sfx) and len(symbol) > len(sfx) + 1 for sfx in LEVERAGED_SUFFIXES):
            continue

        last = _safe_float(row.get("last"))
        quote_vol = _safe_float(row.get("quote_volume"))
        if last <= 0 or quote_vol < min_quote_vol_usd:
            continue

        bid = _safe_float(row.get("highest_bid"), last)
        ask = _safe_float(row.get("lowest_ask"), last)
        spread_pct = ((ask - bid) / last * 100.0) if (ask > 0 and bid > 0 and ask >= bid) else 0.0

        filtered.append(
            {
                "pair": pair,
                "symbol": symbol,
                "last": last,
                "change_24h_pct": _safe_float(row.get("change_percentage")),
                "quote_volume_24h": quote_vol,
                "base_volume_24h": _safe_float(row.get("base_volume")),
                "high_24h": _safe_float(row.get("high_24h"), last),
                "low_24h": _safe_float(row.get("low_24h"), last),
                "highest_bid": bid,
                "lowest_ask": ask,
                "spread_pct": round(spread_pct, 4),
            }
        )

    filtered.sort(key=lambda x: x["quote_volume_24h"], reverse=True)
    return filtered[:max_pairs]


def fetch_gateio_klines(
    pair: str,
    interval: str = "1h",
    limit: int = 160,
) -> List[Dict[str, float]]:
    """Fetch OHLCV bars from Gate.io spot candlesticks.

    Gate.io row layout:
      [0] timestamp (seconds)
      [1] quote_volume
      [2] close
      [3] high
      [4] low
      [5] open
      [6] base_volume
    """
    url = f"{GATE_BASE_URL}/candlesticks?currency_pair={pair}&interval={interval}&limit={limit}"
    raw = _http_get_json(url, timeout=12.0, retries=2)
    if not isinstance(raw, list):
        return []

    by_ts: Dict[int, Dict[str, float]] = {}
    for row in raw:
        if not isinstance(row, list) or len(row) < 6:
            continue
        ts = int(_safe_float(row[0]))
        if ts <= 0:
            continue
        close = _safe_float(row[2])
        high = _safe_float(row[3])
        low = _safe_float(row[4])
        open_p = _safe_float(row[5])
        quote_vol = _safe_float(row[1])
        base_vol = _safe_float(row[6]) if len(row) >= 7 else 0.0
        if close <= 0 or high <= 0 or low <= 0 or open_p <= 0:
            continue
        by_ts[ts] = {
            "time": ts,
            "open": open_p,
            "high": high,
            "low": low,
            "close": close,
            "volume": quote_vol,
            "base_volume": base_vol,
        }

    return [by_ts[t] for t in sorted(by_ts.keys())]


def fetch_coingecko_mcap_map(symbols: List[str] | None = None) -> Dict[str, float]:
    """Best-effort single-request market cap map (uppercase symbol -> USD mcap)."""
    wanted = {s.upper() for s in symbols} if symbols else None
    try:
        raw = _http_get_json(COINGECKO_MARKETS_URL, timeout=8.0, retries=0)
    except Exception:
        return {}
    if not isinstance(raw, list):
        return {}

    result: Dict[str, float] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        sym = str(item.get("symbol") or "").upper()
        if not sym:
            continue
        if wanted is not None and sym not in wanted:
            continue
        mcap = _safe_float(item.get("market_cap"))
        # Preserve highest-mcap coin when tickers collide
        if mcap > result.get(sym, 0.0):
            result[sym] = mcap
    return result
