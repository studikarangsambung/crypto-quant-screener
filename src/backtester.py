"""Causal walk-forward backtester for EMA/RSI/MACD + ATR risk model."""

from __future__ import annotations

from typing import Any, Dict, List

from .indicators import atr, ema, macd, rsi


def run_ema_rsi_atr_backtest(
    bars: List[Dict[str, float]],
    atr_sl_mult: float = 1.8,
    rr_target: float = 2.2,
    fee_pct_round_trip: float = 0.2,
) -> Dict[str, Any]:
    """Simulate a strictly causal long-only strategy on historical OHLCV bars.

    Entry rule (evaluated at close of bar i, executed at open of bar i+1):
      - close[i] > ema20[i] > ema50[i]
      - 48 <= rsi14[i] <= 68
      - macd_hist[i] > 0
    Exit rule (intra-bar chronological check, conservative SL before TP):
      - stop_loss = entry - atr_sl_mult * atr14[i]
      - take_profit = entry + (entry - stop_loss) * rr_target
    """
    empty = {
        "trades": 0,
        "wins": 0,
        "losses": 0,
        "win_rate_pct": 0.0,
        "profit_factor": 0.0,
        "total_return_pct": 0.0,
        "max_drawdown_pct": 0.0,
        "avg_trade_pct": 0.0,
    }
    n = len(bars)
    if n < 60:
        return empty

    closes = [b["close"] for b in bars]
    ema20 = ema(closes, 20)
    ema50 = ema(closes, 50)
    rsi14 = rsi(closes, 14)
    macd_data = macd(closes)
    hist = macd_data["histogram"]
    atr_vals = atr(bars, 14)["values"]

    trades_pct: List[float] = []
    in_pos = False
    entry = 0.0
    sl = 0.0
    tp = 0.0
    pending_entry = False
    pending_atr = 0.0

    for i in range(50, n):
        bar = bars[i]

        # Execute signal generated at close of previous bar
        if not in_pos and pending_entry:
            entry = bar["open"]
            risk = max(pending_atr * atr_sl_mult, entry * 0.015)
            risk = min(risk, entry * 0.12)
            sl = entry - risk
            tp = entry + risk * rr_target
            in_pos = True
            pending_entry = False

        # Manage open position conservatively: check SL before TP
        if in_pos:
            hit_sl = bar["low"] <= sl
            hit_tp = bar["high"] >= tp
            if hit_sl:
                pnl = ((sl - entry) / entry) * 100.0 - fee_pct_round_trip
                trades_pct.append(pnl)
                in_pos = False
            elif hit_tp:
                pnl = ((tp - entry) / entry) * 100.0 - fee_pct_round_trip
                trades_pct.append(pnl)
                in_pos = False
            elif i == n - 1:
                # Mark-to-market exit at end of test window
                pnl = ((bar["close"] - entry) / entry) * 100.0 - fee_pct_round_trip
                trades_pct.append(pnl)
                in_pos = False
            continue

        # Check signal at close of bar i for entry on bar i+1
        if i >= n - 1:
            continue
        e20 = ema20[i]
        e50 = ema50[i]
        r = rsi14[i]
        h = hist[i]
        a = atr_vals[i]
        if None in (e20, e50, r, h, a) or float(a) <= 0:
            continue
        if closes[i] > float(e20) > float(e50) and 48.0 <= float(r) <= 68.0 and float(h) > 0:
            pending_entry = True
            pending_atr = float(a)

    total_trades = len(trades_pct)
    if total_trades == 0:
        return empty

    wins = sum(1 for p in trades_pct if p > 0)
    losses = sum(1 for p in trades_pct if p <= 0)
    gross_profit = sum(p for p in trades_pct if p > 0)
    gross_loss = abs(sum(p for p in trades_pct if p < 0))
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (9.99 if gross_profit > 0 else 0.0)

    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for p in trades_pct:
        equity *= max(0.01, 1.0 + p / 100.0)
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak * 100.0 if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd

    total_ret = (equity - 1.0) * 100.0
    avg_trade = sum(trades_pct) / total_trades

    return {
        "trades": total_trades,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(wins / total_trades * 100.0, 1),
        "profit_factor": profit_factor,
        "total_return_pct": round(total_ret, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "avg_trade_pct": round(avg_trade, 2),
    }
