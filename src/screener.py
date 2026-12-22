"""Four-pillar quantitative scoring engine & ATR-based trade plan builder."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .backtester import run_ema_rsi_atr_backtest
from .indicators import (
    adx,
    atr,
    bollinger_bands,
    classify_structure,
    ema,
    macd,
    rsi,
    volume_stats,
)


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _grade_from_score(score: float) -> str:
    if score >= 80:
        return "A"
    if score >= 72:
        return "B+"
    if score >= 64:
        return "B"
    return "C"


def _round_price(val: float) -> float:
    if val <= 0:
        return 0.0
    if val >= 1000:
        return round(val, 2)
    if val >= 10:
        return round(val, 3)
    if val >= 1:
        return round(val, 4)
    if val >= 0.01:
        return round(val, 5)
    if val >= 0.0001:
        return round(val, 7)
    return round(val, 9)


def evaluate_asset(
    ticker: Dict[str, Any],
    bars_1h: List[Dict[str, float]],
    bars_4h: List[Dict[str, float]],
    bars_1d: List[Dict[str, float]],
    mcap_usd: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """Score one USDT spot pair across 4 transparent quantitative pillars (0-25 each)."""
    if len(bars_1h) < 55:
        return None

    closes_1h = [b["close"] for b in bars_1h]
    price = closes_1h[-1]
    if price <= 0:
        return None

    ema20_1h = ema(closes_1h, 20)
    ema50_1h = ema(closes_1h, 50)
    ema200_1h = ema(closes_1h, 200) if len(closes_1h) >= 200 else ema(closes_1h, 100)
    rsi14_1h = rsi(closes_1h, 14)
    bb_1h = bollinger_bands(closes_1h, 20, 2.0)
    macd_1h = macd(closes_1h)
    atr_1h = atr(bars_1h, 14)
    adx_1h = adx(bars_1h, 14)
    vol_1h = volume_stats(bars_1h, 20)

    e20 = ema20_1h[-1]
    e50 = ema50_1h[-1]
    e_long = ema200_1h[-1]
    rsi_val = rsi14_1h[-1]
    adx_val = adx_1h["adx"]
    plus_di = adx_1h["plus_di"]
    minus_di = adx_1h["minus_di"]
    atr_val = atr_1h["latest"]
    atr_pct = atr_1h["atr_pct"]
    rvol = vol_1h["rvol"]
    vol_z = vol_1h["vol_zscore"]

    # Higher timeframe 4H alignment
    tf4h_bull = False
    if len(bars_4h) >= 52:
        c4 = [b["close"] for b in bars_4h]
        e20_4 = ema(c4, 20)[-1]
        e50_4 = ema(c4, 50)[-1]
        if e20_4 is not None and e50_4 is not None:
            tf4h_bull = c4[-1] >= e20_4 and e20_4 >= e50_4 * 0.995

    # Pillar 1: Trend Score (0-25)
    trend = 4.0
    if e20 is not None and price > e20:
        trend += 4.5
    if e20 is not None and e50 is not None and e20 > e50:
        trend += 5.0
    if e_long is not None and price > e_long:
        trend += 3.5
    if tf4h_bull:
        trend += 4.0
    if adx_val is not None:
        if adx_val >= 25 and (plus_di or 0) >= (minus_di or 0):
            trend += 4.0
        elif adx_val >= 18:
            trend += 2.0
    trend_score = round(_clamp(trend, 0.0, 25.0), 1)

    # Pillar 2: Momentum Score (0-25)
    mom = 6.0
    if rsi_val is not None:
        if 50 <= rsi_val <= 66:
            mom += 10.0
        elif 44 <= rsi_val < 50 or 66 < rsi_val <= 72:
            mom += 7.0
        elif 32 <= rsi_val < 44:
            mom += 4.5
        elif rsi_val > 76:
            mom -= 4.0  # Overbought chase penalty
        elif rsi_val < 30:
            mom -= 2.5  # Falling-knife penalty
    if macd_1h["latest_hist"] is not None:
        if macd_1h["latest_hist"] > 0:
            mom += 4.0
        if macd_1h["hist_slope_up"]:
            mom += 3.0
    if macd_1h["bullish_cross"]:
        mom += 2.5
    momentum_score = round(_clamp(mom, 0.0, 25.0), 1)

    # Pillar 3: Volatility & Compression Score (0-25)
    volat = 8.0
    if bb_1h["is_squeeze"]:
        volat += 9.0
    elif bb_1h["bw_percentile"] is not None and bb_1h["bw_percentile"] <= 45.0:
        volat += 5.5
    pb = bb_1h["latest_pct_b"]
    if pb is not None:
        if 0.45 <= pb <= 0.95:
            volat += 4.0
        elif pb > 1.05:
            volat -= 2.0
    if atr_pct is not None:
        if 1.0 <= atr_pct <= 5.5:
            volat += 4.0
        elif 0.6 <= atr_pct <= 7.5:
            volat += 2.0
        elif atr_pct > 10.0:
            volat -= 3.0
    volatility_score = round(_clamp(volat, 0.0, 25.0), 1)

    # Pillar 4: Liquidity & Participation Score (0-25)
    qv = float(ticker.get("quote_volume_24h") or 0.0)
    spread = float(ticker.get("spread_pct") or 0.0)
    liq = 3.0
    if qv >= 100_000_000:
        liq += 9.0
    elif qv >= 25_000_000:
        liq += 7.5
    elif qv >= 10_000_000:
        liq += 6.0
    else:
        liq += 4.0

    if rvol is not None:
        if rvol >= 1.8:
            liq += 6.0
        elif rvol >= 1.25:
            liq += 4.5
        elif rvol >= 0.9:
            liq += 2.5
    if vol_z is not None and vol_z >= 1.0:
        liq += 2.5
    if spread <= 0.08:
        liq += 4.5
    elif spread <= 0.20:
        liq += 3.0
    elif spread <= 0.40:
        liq += 1.5
    liquidity_score = round(_clamp(liq, 0.0, 25.0), 1)

    total_score = round(trend_score + momentum_score + volatility_score + liquidity_score, 1)
    grade = _grade_from_score(total_score)

    structure = classify_structure(
        bars_1h,
        ema20_1h,
        ema50_1h,
        bb_1h,
        rsi_val,
        adx_val,
        rvol,
    )

    # ATR-based execution plan (never chase above price)
    eff_atr = atr_val if (atr_val is not None and atr_val > 0) else price * 0.025
    anchor = min(price, e20) if (e20 is not None and price > e20 and (price - e20) / price <= 0.03) else price
    entry_low = _round_price(max(anchor - 0.55 * eff_atr, price * 0.92))
    entry_high = _round_price(min(price + 0.08 * eff_atr, max(entry_low * 1.005, price * 1.002)))
    entry_mid = (entry_low + entry_high) / 2.0

    raw_risk = max(1.8 * eff_atr, entry_mid * 0.025)
    risk = min(raw_risk, entry_mid * 0.12)
    stop_loss = _round_price(entry_mid - risk)
    eff_risk = max(entry_mid - stop_loss, entry_mid * 0.02)

    tp1 = _round_price(entry_mid + 1.8 * eff_risk)
    tp2 = _round_price(entry_mid + 3.0 * eff_risk)
    tp3 = _round_price(entry_mid + 4.5 * eff_risk)
    risk_pct = round(eff_risk / entry_mid * 100.0, 2)
    rr_tp1 = round((tp1 - entry_mid) / eff_risk, 2)

    bt = run_ema_rsi_atr_backtest(bars_1h, atr_sl_mult=1.8, rr_target=2.2)

    return {
        "symbol": ticker["symbol"],
        "pair": ticker["pair"],
        "price": _round_price(price),
        "change_24h_pct": round(float(ticker.get("change_24h_pct") or 0.0), 2),
        "quote_volume_24h": round(qv, 2),
        "market_cap_usd": round(mcap_usd, 2) if mcap_usd > 0 else 0.0,
        "spread_pct": ticker.get("spread_pct", 0.0),
        "score": total_score,
        "grade": grade,
        "pillars": {
            "trend": trend_score,
            "momentum": momentum_score,
            "volatility": volatility_score,
            "liquidity": liquidity_score,
        },
        "structure": structure,
        "tf4h_aligned": tf4h_bull,
        "metrics": {
            "ema20": _round_price(e20) if e20 is not None else None,
            "ema50": _round_price(e50) if e50 is not None else None,
            "rsi14": round(rsi_val, 1) if rsi_val is not None else None,
            "adx14": adx_val,
            "macd_hist": round(macd_1h["latest_hist"], 8) if macd_1h["latest_hist"] is not None else None,
            "atr_pct": round(atr_pct, 2) if atr_pct is not None else None,
            "bb_width_pct": round(bb_1h["latest_bw_pct"], 2) if bb_1h["latest_bw_pct"] is not None else None,
            "bb_squeeze": bool(bb_1h["is_squeeze"]),
            "rvol": rvol,
            "vol_zscore": vol_z,
        },
        "plan": {
            "entry_low": entry_low,
            "entry_high": entry_high,
            "entry_mid": _round_price(entry_mid),
            "stop_loss": stop_loss,
            "tp1": tp1,
            "tp2": tp2,
            "tp3": tp3,
            "risk_pct": risk_pct,
            "rr_tp1": rr_tp1,
        },
        "backtest_1h": bt,
        "_bars": {
            "1h": bars_1h[-140:],
            "4h": bars_4h[-120:],
            "1d": bars_1d[-120:],
        },
    }
