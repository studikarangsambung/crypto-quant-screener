"""Unit tests for Google News RSS parser and filtering logic."""

from __future__ import annotations

import unittest

from src.news_feed import parse_google_news_rss

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Google News Test</title>
    <item>
      <title>Solana DEX Volume Jumps Above Monthly Average - CoinDesk</title>
      <link>https://news.google.com/rss/articles/1</link>
      <pubDate>Mon, 21 Dec 2026 08:00:00 GMT</pubDate>
      <source url="https://www.coindesk.com">CoinDesk</source>
    </item>
    <item>
      <title>Bitcoin ETF Inflows Rebound Ahead of Year End - Reuters</title>
      <link>https://news.google.com/rss/articles/2</link>
      <pubDate>Tue, 22 Dec 2026 10:30:00 GMT</pubDate>
      <source url="https://www.reuters.com">Reuters</source>
    </item>
    <item>
      <title>Bitcoin ETF Inflows Rebound Ahead of Year End! - Bloomberg</title>
      <link>https://news.google.com/rss/articles/3</link>
      <pubDate>Tue, 22 Dec 2026 09:00:00 GMT</pubDate>
      <source url="https://www.bloomberg.com">Bloomberg</source>
    </item>
    <item>
      <title>SOL Price Prediction 2027 - SpamSite</title>
      <link>https://news.google.com/rss/articles/4</link>
      <pubDate>Tue, 22 Dec 2026 11:00:00 GMT</pubDate>
      <source url="https://spamsite.example">SpamSite</source>
    </item>
    <item>
      <title>How to buy Bitcoin safely in 2026 - GuideBlog</title>
      <link>https://news.google.com/rss/articles/5</link>
      <pubDate>Tue, 22 Dec 2026 11:15:00 GMT</pubDate>
      <source url="https://guideblog.example">GuideBlog</source>
    </item>
    <item>
      <title>Ethereum Layer-2 Throughput Hits Record High - The Block</title>
      <link>https://news.google.com/rss/articles/6</link>
      <pubDate>Mon, 21 Dec 2026 04:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""


class TestNewsFeed(unittest.TestCase):
    def test_parse_filters_spam_deduplicates_and_sorts(self):
        items = parse_google_news_rss(SAMPLE_RSS, limit=5)
        self.assertEqual(len(items), 3)

        # Newest item first (Tue 22 Dec 10:30 GMT)
        self.assertEqual(items[0]["title"], "Bitcoin ETF Inflows Rebound Ahead of Year End")
        self.assertEqual(items[0]["source"], "Reuters")
        self.assertEqual(items[0]["published_utc"], "2026-12-22 10:30 UTC")
        self.assertEqual(items[0]["published_wib"], "2026-12-22 17:30 WIB")
        self.assertGreater(int(items[0]["published_ts"]), int(items[1]["published_ts"]))

        # Publisher stripped from title when <source> tag present
        self.assertEqual(items[1]["title"], "Solana DEX Volume Jumps Above Monthly Average")
        self.assertEqual(items[1]["source"], "CoinDesk")

        # Fallback publisher split when <source> tag absent
        self.assertEqual(items[2]["title"], "Ethereum Layer-2 Throughput Hits Record High")
        self.assertEqual(items[2]["source"], "The Block")

    def test_limit_and_invalid_xml(self):
        self.assertEqual(len(parse_google_news_rss(SAMPLE_RSS, limit=1)), 1)
        self.assertEqual(parse_google_news_rss("<broken", limit=5), [])
        self.assertEqual(parse_google_news_rss("", limit=5), [])


if __name__ == "__main__":
    unittest.main()
