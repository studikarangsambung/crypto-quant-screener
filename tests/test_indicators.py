"""Unit tests for technical indicators and causal backtester."""

from __future__ import annotations

import math
import unittest

from src.backtester import run_ema_rsi_atr_backtest
from src.indicators import adx, atr, bollinger_bands, ema, macd, rsi, sma, volume_stats


def _make_bars(count: int = 120, drift: float = 0.3, amp: float = 1.2):
    bars = []
    price = 100.0
    for i in range(count):
        wave = math.sin(i * 0.35) * amp
        open_p = price
        close_p = max(1.0, price + drift + wave * 0.4)
        high_p = max(open_p, close_p) + 0.8 + abs(wave) * 0.2
        low_p = max(0.5, min(open_p, close_p) - 0.7 - abs(wave) * 0.2)
        vol = 1000.0 + (i % 10) * 50.0 + (400.0 if i == count - 1 else 0.0)
        bars.append(
            {
                "time": 1700000000 + i * 3600,
                "open": open_p,
                "high": high_p,
                "low": low_p,
                "close": close_p,
                "volume": vol,
            }
        )
        price = close_p
    return bars


class TestIndicators(unittest.TestCase):
    def test_sma_and_ema(self):
        vals = [float(i) for i in range(1, 31)]
        s = sma(vals, 5)
        e = ema(vals, 5)
        self.assertIsNone(s[3])
        self.assertAlmostEqual(s[4], 3.0, places=5)
        self.assertAlmostEqual(s[-1], 28.0, places=5)
        self.assertIsNone(e[3])
        self.assertAlmostEqual(e[4], 3.0, places=5)
        self.assertGreater(e[-1], 27.0)

    def test_rsi_bounds(self):
        bars = _make_bars(80, drift=0.6, amp=0.5)
        r = rsi([b["close"] for b in bars], 14)
        self.assertIsNone(r[13])
        self.assertIsNotNone(r[-1])
        self.assertTrue(0.0 <= float(r[-1]) <= 100.0)
        self.assertGreater(float(r[-1]), 55.0)

    def test_bollinger_bands_and_squeeze(self):
        closes = [100.0 + (0.05 if i % 2 == 0 else -0.05) for i in range(80)]
        bb = bollinger_bands(closes, 20, 2.0)
        self.assertIsNotNone(bb["upper"][-1])
        self.assertGreater(float(bb["upper"][-1]), float(bb["lower"][-1]))
        # Flat 0.1% range must NOT falsely trigger squeeze due to 0.8% floor
        self.assertFalse(bb["is_squeeze"])

    def test_macd_structure(self):
        bars = _make_bars(90, drift=0.4, amp=0.8)
        m = macd([b["close"] for b in bars])
        self.assertEqual(len(m["histogram"]), 90)
        self.assertIsNotNone(m["latest_hist"])
        self.assertIsNotNone(m["latest_macd"])

    def test_atr_and_adx(self):
        bars = _make_bars(90, drift=0.5, amp=0.9)
        a = atr(bars, 14)
        d = adx(bars, 14)
        self.assertIsNotNone(a["latest"])
        self.assertGreater(float(a["latest"]), 0.0)
        self.assertIsNotNone(d["adx"])
        self.assertTrue(0.0 <= float(d["adx"]) <= 100.0)

    def test_volume_stats(self):
        bars = _make_bars(40)
        vs = volume_stats(bars, 20)
        self.assertIsNotNone(vs["rvol"])
        self.assertGreater(float(vs["rvol"]), 1.0)
        self.assertGreater(float(vs["vol_zscore"]), 0.5)

    def test_backtester_causal(self):
        bars = _make_bars(150, drift=0.45, amp=1.0)
        res = run_ema_rsi_atr_backtest(bars, atr_sl_mult=1.8, rr_target=2.0)
        self.assertIn("trades", res)
        self.assertIn("win_rate_pct", res)
        self.assertIn("profit_factor", res)
        self.assertGreaterEqual(res["trades"], 0)
        self.assertTrue(0.0 <= res["win_rate_pct"] <= 100.0)


if __name__ == "__main__":
    unittest.main()
