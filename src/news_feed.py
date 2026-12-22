"""Informational Google News RSS feed fetcher (Python standard library only).

Fetches recent market and asset-specific headlines without modifying the
four-pillar quantitative technical score.
"""

from __future__ import annotations

import email.utils
import html
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Dict, List

WIB = timezone(timedelta(hours=7))
_SSL_CTX = ssl.create_default_context()
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
}

SYMBOL_NAMES: Dict[str, str] = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "XRP": "XRP Ripple",
    "BNB": "BNB Binance",
    "DOGE": "Dogecoin",
    "LTC": "Litecoin",
    "TRX": "TRON",
    "ADA": "Cardano",
    "AVAX": "Avalanche",
    "LINK": "Chainlink",
    "DOT": "Polkadot",
    "SUI": "Sui",
    "TON": "Toncoin",
    "NEAR": "Near Protocol",
    "UNI": "Uniswap",
    "AAVE": "Aave",
    "ARB": "Arbitrum",
    "OP": "Optimism",
    "APT": "Aptos",
    "INJ": "Injective",
    "TAO": "Bittensor",
    "FET": "Fetch.ai",
    "RENDER": "Render",
    "WLD": "Worldcoin",
    "PEPE": "Pepe coin",
    "ONDO": "Ondo Finance",
    "HYPE": "Hyperliquid",
    "ALGO": "Algorand",
    "ZEC": "Zcash",
    "ATOM": "Cosmos",
    "FIL": "Filecoin",
    "ETC": "Ethereum Classic",
    "BCH": "Bitcoin Cash",
    "XLM": "Stellar",
    "HBAR": "Hedera",
    "ICP": "Internet Computer",
    "VET": "VeChain",
    "POL": "Polygon",
    "SHIB": "Shiba Inu",
    "BONK": "Bonk",
    "WIF": "dogwifhat",
}

_SEO_SPAM_PATTERNS = (
    "price prediction",
    "how to buy",
    "how to sell",
    "where to buy",
    "live price & chart",
    "what is the price of",
    "historical data & market cap",
)


def _normalize_key(title: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return cleaned[:72]


def _clean_title(raw_title: str, source: str) -> tuple[str, str]:
    title = html.unescape(str(raw_title or "")).strip()
    pub = html.unescape(str(source or "")).strip()
    if pub and title.endswith(f" - {pub}"):
        title = title[: -(len(pub) + 3)].strip()
    elif not pub and " - " in title:
        head, tail = title.rsplit(" - ", 1)
        if head.strip() and 1 <= len(tail.strip()) <= 48:
            title = head.strip()
            pub = tail.strip()
    return title, pub or "Google News"


def _parse_pubdate(raw_date: str) -> tuple[str, str, int]:
    if not raw_date:
        return "", "", 0
    try:
        dt = email.utils.parsedate_to_datetime(raw_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_utc = dt.astimezone(timezone.utc)
        dt_wib = dt_utc.astimezone(WIB)
        return (
            dt_utc.strftime("%Y-%m-%d %H:%M UTC"),
            dt_wib.strftime("%Y-%m-%d %H:%M WIB"),
            int(dt_utc.timestamp()),
        )
    except Exception:
        return "", "", 0


def parse_google_news_rss(xml_text: str, limit: int = 5) -> List[Dict[str, object]]:
    """Parse Google News RSS XML into clean, deduplicated, newest-first headline dicts."""
    if not xml_text or limit <= 0:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    seen: set[str] = set()
    items: List[Dict[str, object]] = []

    for node in root.findall(".//item"):
        raw_title = node.findtext("title") or ""
        link = (node.findtext("link") or "").strip()
        pub_date = (node.findtext("pubDate") or "").strip()
        source_node = node.find("source")
        raw_source = (source_node.text or "").strip() if source_node is not None else ""

        title, source = _clean_title(raw_title, raw_source)
        if not title or not link:
            continue
        low_title = title.lower()
        if any(pat in low_title for pat in _SEO_SPAM_PATTERNS):
            continue

        dedup_key = _normalize_key(title)
        if not dedup_key or dedup_key in seen:
            continue
        seen.add(dedup_key)

        pub_utc, pub_wib, pub_ts = _parse_pubdate(pub_date)
        items.append(
            {
                "title": title,
                "source": source,
                "url": link,
                "published_utc": pub_utc,
                "published_wib": pub_wib,
                "published_ts": pub_ts,
            }
        )

    items.sort(key=lambda x: int(x.get("published_ts") or 0), reverse=True)
    return items[:limit]


def _fetch_rss_query(query: str, limit: int, timeout: float = 8.0) -> List[Dict[str, object]]:
    encoded = urllib.parse.quote_plus(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
    req = urllib.request.Request(url, headers=_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
        return []
    return parse_google_news_rss(raw, limit=limit)


def fetch_coin_google_news(
    symbol: str,
    limit: int = 4,
    days: int = 7,
) -> List[Dict[str, object]]:
    """Fetch recent Google News RSS headlines for one spot ticker."""
    sym = str(symbol or "").upper().strip()
    if not sym:
        return []
    name = SYMBOL_NAMES.get(sym)
    if name:
        query = f'("{name}" OR "{sym}") (crypto OR cryptocurrency OR token OR blockchain) when:{days}d'
    else:
        query = f'"{sym}" (crypto OR cryptocurrency OR token OR exchange OR USDT) when:{days}d'
    return _fetch_rss_query(query, limit=limit)


def fetch_market_google_news(
    limit: int = 10,
    days: int = 3,
) -> List[Dict[str, object]]:
    """Fetch recent broader crypto market headlines from Google News RSS."""
    query = f'(cryptocurrency OR bitcoin OR altcoin OR "crypto market") when:{days}d'
    return _fetch_rss_query(query, limit=limit)
