"""Pure Python quantitative technical indicators & price-structure classifier."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional


def sma(values: List[float], period: int) -> List[Optional[float]]:
    n = len(values)
    out: List[Optional[float]] = [None] * n
    if period <= 0 or n < period:
        return out
    window_sum = sum(values[:period])
    out[period - 1] = window_sum / period
    for i in range(period, n):
        window_sum += values[i] - values[i - period]
        out[i] = window_sum / period
    return out


def ema(values: List[float], period: int) -> List[Optional[float]]:
    n = len(values)
    out: List[Optional[float]] = [None] * n
    if period <= 0 or n < period:
        return out
    k = 2.0 / (period + 1.0)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, n):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def rsi(closes: List[float], period: int = 14) -> List[Optional[float]]:
    """Wilder-smoothed Relative Strength Index."""
    n = len(closes)
    out: List[Optional[float]] = [None] * n
    if period <= 0 or n <= period:
        return out

    gains: List[float] = []
    losses: List[float] = []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))

    for i in range(period + 1, n):
        diff = closes[i] - closes[i - 1]
        gain = max(diff, 0.0)
        loss = max(-diff, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        if avg_loss == 0:
            out[i] = 100.0 if avg_gain > 0 else 50.0
        else:
            out[i] = 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def bollinger_bands(
    closes: List[float],
    period: int = 20,
    num_std: float = 2.0,
) -> Dict[str, Any]:
    """Return Bollinger Bands arrays and latest squeeze state."""
    n = len(closes)
    upper: List[Optional[float]] = [None] * n
    mid: List[Optional[float]] = [None] * n
    lower: List[Optional[float]] = [None] * n
    bw_pct: List[Optional[float]] = [None] * n
    percent_b: List[Optional[float]] = [None] * n

    if period <= 0 or n < period:
        return {
            "upper": upper,
            "mid": mid,
            "lower": lower,
            "bandwidth_pct": bw_pct,
            "percent_b": percent_b,
            "latest_bw_pct": None,
            "latest_pct_b": None,
            "bw_percentile": None,
            "is_squeeze": False,
        }

    for i in range(period - 1, n):
        window = closes[i - period + 1 : i + 1]
        mean = sum(window) / period
        var = sum((x - mean) ** 2 for x in window) / period
        std = math.sqrt(var)
        u = mean + num_std * std
        l = mean - num_std * std
        mid[i] = mean
        upper[i] = u
        lower[i] = l
        bw_pct[i] = ((u - l) / mean * 100.0) if mean > 0 else 0.0
        span = u - l
        percent_b[i] = ((closes[i] - l) / span) if span > 0 else 0.5

    recent_bw = [x for x in bw_pct[-60:] if x is not None]
    latest_bw = bw_pct[-1]
    latest_pb = percent_b[-1]
    bw_percentile: Optional[float] = None
    is_squeeze = False
    if latest_bw is not None and len(recent_bw) >= 15:
        below_or_eq = sum(1 for x in recent_bw if x <= latest_bw)
        bw_percentile = (below_or_eq / len(recent_bw)) * 100.0
        # Require >= 0.8% bandwidth to ignore flat/pegged anomalies
        is_squeeze = bw_percentile <= 25.0 and latest_bw >= 0.8

    return {
        "upper": upper,
        "mid": mid,
        "lower": lower,
        "bandwidth_pct": bw_pct,
        "percent_b": percent_b,
        "latest_bw_pct": latest_bw,
        "latest_pct_b": latest_pb,
        "bw_percentile": round(bw_percentile, 1) if bw_percentile is not None else None,
        "is_squeeze": is_squeeze,
    }


def macd(
    closes: List[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> Dict[str, Any]:
    """Return MACD line, signal line, histogram, and bullish crossover flag."""
    n = len(closes)
    empty_line: List[Optional[float]] = [None] * n
    if n < slow + signal:
        return {
            "macd_line": empty_line,
            "signal_line": empty_line,
            "histogram": empty_line,
            "latest_macd": None,
            "latest_signal": None,
            "latest_hist": None,
            "hist_slope_up": False,
            "bullish_cross": False,
        }

    ema_fast = ema(closes, fast)
    ema_slow = ema(closes, slow)
    macd_line: List[Optional[float]] = [None] * n
    valid_vals: List[float] = []
    valid_idx: List[int] = []
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            val = float(ema_fast[i]) - float(ema_slow[i])
            macd_line[i] = val
            valid_vals.append(val)
            valid_idx.append(i)

    sig_compact = ema(valid_vals, signal)
    signal_line: List[Optional[float]] = [None] * n
    histogram: List[Optional[float]] = [None] * n
    for idx_pos, bar_i in enumerate(valid_idx):
        s_val = sig_compact[idx_pos]
        if s_val is not None:
            signal_line[bar_i] = s_val
            histogram[bar_i] = float(macd_line[bar_i]) - float(s_val)

    hist_vals = [x for x in histogram if x is not None]
    hist_slope_up = len(hist_vals) >= 2 and hist_vals[-1] > hist_vals[-2]
    bullish_cross = False
    if len(hist_vals) >= 2:
        bullish_cross = hist_vals[-2] <= 0 < hist_vals[-1]
    elif len(hist_vals) >= 3:
        bullish_cross = hist_vals[-3] <= 0 < hist_vals[-2]

    return {
        "macd_line": macd_line,
        "signal_line": signal_line,
        "histogram": histogram,
        "latest_macd": macd_line[-1],
        "latest_signal": signal_line[-1],
        "latest_hist": histogram[-1],
        "hist_slope_up": hist_slope_up,
        "bullish_cross": bullish_cross,
    }


def atr(bars: List[Dict[str, float]], period: int = 14) -> Dict[str, Any]:
    """Wilder Average True Range and percentage relative to latest close."""
    n = len(bars)
    out: List[Optional[float]] = [None] * n
    if n <= period:
        return {"values": out, "latest": None, "atr_pct": None}

    trs: List[float] = [0.0]
    for i in range(1, n):
        h = bars[i]["high"]
        l = bars[i]["low"]
        pc = bars[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))

    prev = sum(trs[1 : period + 1]) / period
    out[period] = prev
    for i in range(period + 1, n):
        prev = (prev * (period - 1) + trs[i]) / period
        out[i] = prev

    latest = out[-1]
    last_close = bars[-1]["close"]
    atr_pct = (latest / last_close * 100.0) if (latest is not None and last_close > 0) else None
    return {"values": out, "latest": latest, "atr_pct": atr_pct}


def adx(bars: List[Dict[str, float]], period: int = 14) -> Dict[str, Optional[float]]:
    """Wilder Average Directional Index (+DI, -DI, ADX)."""
    n = len(bars)
    if n < period * 2 + 1:
        return {"adx": None, "plus_di": None, "minus_di": None}

    tr_list: List[float] = []
    plus_dm: List[float] = []
    minus_dm: List[float] = []
    for i in range(1, n):
        up_move = bars[i]["high"] - bars[i - 1]["high"]
        down_move = bars[i - 1]["low"] - bars[i]["low"]
        plus_dm.append(up_move if (up_move > down_move and up_move > 0) else 0.0)
        minus_dm.append(down_move if (down_move > up_move and down_move > 0) else 0.0)
        pc = bars[i - 1]["close"]
        tr_list.append(max(bars[i]["high"] - bars[i]["low"], abs(bars[i]["high"] - pc), abs(bars[i]["low"] - pc)))

    sm_tr = sum(tr_list[:period])
    sm_plus = sum(plus_dm[:period])
    sm_minus = sum(minus_dm[:period])

    dx_list: List[float] = []
    last_pdi = 0.0
    last_mdi = 0.0

    for i in range(period, len(tr_list)):
        if i > period:
            sm_tr = sm_tr - (sm_tr / period) + tr_list[i]
            sm_plus = sm_plus - (sm_plus / period) + plus_dm[i]
            sm_minus = sm_minus - (sm_minus / period) + minus_dm[i]
        pdi = (100.0 * sm_plus / sm_tr) if sm_tr > 0 else 0.0
        mdi = (100.0 * sm_minus / sm_tr) if sm_tr > 0 else 0.0
        di_sum = pdi + mdi
        dx = (100.0 * abs(pdi - mdi) / di_sum) if di_sum > 0 else 0.0
        dx_list.append(dx)
        last_pdi = pdi
        last_mdi = mdi

    if len(dx_list) < period:
        return {"adx": None, "plus_di": round(last_pdi, 2), "minus_di": round(last_mdi, 2)}

    adx_val = sum(dx_list[:period]) / period
    for i in range(period, len(dx_list)):
        adx_val = (adx_val * (period - 1) + dx_list[i]) / period

    return {
        "adx": round(adx_val, 2),
        "plus_di": round(last_pdi, 2),
        "minus_di": round(last_mdi, 2),
    }


def volume_stats(bars: List[Dict[str, float]], window: int = 20) -> Dict[str, Optional[float]]:
    """Compute relative volume (RVOL), volume Z-score, and 20-bar volume SMA."""
    if len(bars) < window + 1:
        return {"rvol": None, "vol_zscore": None, "vol_sma20": None}

    vols = [b.get("volume", 0.0) for b in bars]
    hist = vols[-(window + 1) : -1]
    latest = vols[-1]
    mean = sum(hist) / len(hist)
    var = sum((v - mean) ** 2 for v in hist) / len(hist)
    std = math.sqrt(var)

    rvol = (latest / mean) if mean > 0 else None
    zscore = ((latest - mean) / std) if std > 0 else 0.0
    return {
        "rvol": round(rvol, 2) if rvol is not None else None,
        "vol_zscore": round(zscore, 2),
        "vol_sma20": round(mean, 2),
    }


def classify_structure(
    bars: List[Dict[str, float]],
    ema20: List[Optional[float]],
    ema50: List[Optional[float]],
    bb_state: Dict[str, Any],
    rsi_val: Optional[float],
    adx_val: Optional[float],
    rvol: Optional[float],
) -> str:
    """Classify latest price structure into one transparent label."""
    if len(bars) < 25:
        return "RANGE_BOUND"

    close = bars[-1]["close"]
    e20 = ema20[-1]
    e50 = ema50[-1]
    prev_high_20 = max(b["high"] for b in bars[-21:-1])
    bb_upper = bb_state["upper"][-1]
    is_squeeze = bool(bb_state.get("is_squeeze"))
    rv = rvol if rvol is not None else 1.0
    r = rsi_val if rsi_val is not None else 50.0
    ax = adx_val if adx_val is not None else 15.0

    # 1. Breakout expansion above 20-bar high or upper band with volume
    if (close >= prev_high_20 or (bb_upper is not None and close > bb_upper)) and rv >= 1.25 and r >= 52:
        return "BREAKOUT_EXPANSION"

    # 2. Tight Bollinger compression coil
    if is_squeeze:
        return "SQUEEZE_CONSOLIDATION"

    # 3. Pullback into EMA-20 zone inside an intact uptrend
    if e20 is not None and e50 is not None and e20 > e50:
        dist_e20 = abs(close - e20) / e20 * 100.0
        if close >= e50 * 0.992 and dist_e20 <= 2.2 and 40 <= r <= 62:
            return "EMA_PULLBACK"

    # 4. Oversold bounce stabilization
    prev_close = bars[-2]["close"]
    if r <= 38 and close > prev_close and rv >= 0.9:
        return "OVERSOLD_BOUNCE"

    # 5. Established directional trend continuation
    if e20 is not None and e50 is not None and close > e20 > e50 and ax >= 20:
        return "TREND_CONTINUATION"

    return "RANGE_BOUND"
