"""End-to-end CLI pipeline that outputs static JSON/CSV/chart bundles."""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import os
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from .indicators import bollinger_bands, ema
from .market_feed import (
    fetch_coingecko_mcap_map,
    fetch_gateio_klines,
    fetch_gateio_usdt_universe,
)
from .news_feed import fetch_coin_google_news, fetch_market_google_news
from .screener import _round_price, evaluate_asset

WIB = timezone(timedelta(hours=7))


def _serialize_tf_chart(bars: List[Dict[str, float]]) -> Dict[str, Any]:
    closes = [b["close"] for b in bars]
    e20 = ema(closes, 20)
    e50 = ema(closes, 50)
    bb = bollinger_bands(closes, 20, 2.0)

    out_bars: List[Dict[str, float]] = []
    for i, b in enumerate(bars):
        out_bars.append(
            {
                "time": int(b["time"]),
                "open": _round_price(b["open"]),
                "high": _round_price(b["high"]),
                "low": _round_price(b["low"]),
                "close": _round_price(b["close"]),
                "volume": round(float(b.get("volume", 0.0)), 2),
                "ema20": _round_price(e20[i]) if e20[i] is not None else None,
                "ema50": _round_price(e50[i]) if e50[i] is not None else None,
                "bb_upper": _round_price(bb["upper"][i]) if bb["upper"][i] is not None else None,
                "bb_lower": _round_price(bb["lower"][i]) if bb["lower"][i] is not None else None,
            }
        )
    return {"bars": out_bars}


def _fetch_and_score(
    ticker: Dict[str, Any],
    mcap_map: Dict[str, float],
) -> Dict[str, Any] | None:
    pair = ticker["pair"]
    try:
        bars_1h = fetch_gateio_klines(pair, interval="1h", limit=180)
        bars_4h = fetch_gateio_klines(pair, interval="4h", limit=130)
        bars_1d = fetch_gateio_klines(pair, interval="1d", limit=130)
    except Exception:
        return None
    if len(bars_1h) < 55:
        return None
    mcap = mcap_map.get(ticker["symbol"], 0.0)
    return evaluate_asset(ticker, bars_1h, bars_4h, bars_1d, mcap_usd=mcap)


def _write_csv(path: str, rows: List[Dict[str, Any]]) -> None:
    headers = [
        "Rank",
        "Symbol",
        "Pair",
        "Price_USD",
        "Chg_24h_Pct",
        "Quote_Vol_24h_USD",
        "Market_Cap_USD",
        "Spread_Pct",
        "Score",
        "Grade",
        "Trend_Score",
        "Momentum_Score",
        "Volatility_Score",
        "Liquidity_Score",
        "Structure",
        "TF4H_Aligned",
        "RSI_14",
        "ADX_14",
        "ATR_Pct",
        "BB_Width_Pct",
        "BB_Squeeze",
        "RVOL",
        "Entry_Low",
        "Entry_High",
        "Stop_Loss",
        "Risk_Pct",
        "TP1",
        "TP2",
        "TP3",
        "RR_TP1",
        "BT_Trades",
        "BT_WinRate_Pct",
        "BT_ProfitFactor",
        "BT_MaxDD_Pct",
    ]
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for idx, item in enumerate(rows, start=1):
            p = item["pillars"]
            m = item["metrics"]
            pl = item["plan"]
            bt = item["backtest_1h"]
            writer.writerow(
                [
                    idx,
                    item["symbol"],
                    item["pair"],
                    item["price"],
                    item["change_24h_pct"],
                    item["quote_volume_24h"],
                    item["market_cap_usd"],
                    item["spread_pct"],
                    item["score"],
                    item["grade"],
                    p["trend"],
                    p["momentum"],
                    p["volatility"],
                    p["liquidity"],
                    item["structure"],
                    item["tf4h_aligned"],
                    m["rsi14"],
                    m["adx14"],
                    m["atr_pct"],
                    m["bb_width_pct"],
                    m["bb_squeeze"],
                    m["rvol"],
                    pl["entry_low"],
                    pl["entry_high"],
                    pl["stop_loss"],
                    pl["risk_pct"],
                    pl["tp1"],
                    pl["tp2"],
                    pl["tp3"],
                    pl["rr_tp1"],
                    bt["trades"],
                    bt["win_rate_pct"],
                    bt["profit_factor"],
                    bt["max_drawdown_pct"],
                ]
            )


def run_pipeline(max_scan: int = 90, top_n: int = 20, out_dir: str = "docs/data") -> Dict[str, Any]:
    os.makedirs(out_dir, exist_ok=True)
    charts_dir = os.path.join(out_dir, "charts")
    os.makedirs(charts_dir, exist_ok=True)

    universe = fetch_gateio_usdt_universe(min_quote_vol_usd=1_000_000.0, max_pairs=max_scan)
    if not universe:
        raise RuntimeError("No spot USDT pairs returned from Gate.io.")

    # Ensure core benchmarks are always included
    present = {t["symbol"] for t in universe}
    benchmarks = ("BTC", "ETH", "SOL")
    if any(b not in present for b in benchmarks):
        full = fetch_gateio_usdt_universe(min_quote_vol_usd=500_000.0, max_pairs=300)
        for row in full:
            if row["symbol"] in benchmarks and row["symbol"] not in present:
                universe.append(row)
                present.add(row["symbol"])

    mcap_map = fetch_coingecko_mcap_map([t["symbol"] for t in universe])

    evaluated: List[Dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(_fetch_and_score, t, mcap_map) for t in universe]
        for fut in concurrent.futures.as_completed(futures):
            res = fut.result()
            if res is not None:
                evaluated.append(res)

    if not evaluated:
        raise RuntimeError("Failed to evaluate any pairs from klines.")

    evaluated.sort(key=lambda x: (x["score"], x["quote_volume_24h"]), reverse=True)

    # Quantitative market breadth (pure price/indicator metrics)
    scanned_count = len(evaluated)
    above_ema50 = sum(
        1 for x in evaluated if x["metrics"]["ema50"] is not None and x["price"] > x["metrics"]["ema50"]
    )
    rsi_vals = [x["metrics"]["rsi14"] for x in evaluated if x["metrics"]["rsi14"] is not None]
    chg_vals = [x["change_24h_pct"] for x in evaluated]
    squeeze_count = sum(1 for x in evaluated if x["metrics"]["bb_squeeze"])
    breakout_count = sum(1 for x in evaluated if x["structure"] == "BREAKOUT_EXPANSION")

    breadth = {
        "scanned_count": scanned_count,
        "above_ema50_pct": round(above_ema50 / scanned_count * 100.0, 1),
        "median_rsi14": round(statistics.median(rsi_vals), 1) if rsi_vals else 50.0,
        "avg_change_24h_pct": round(sum(chg_vals) / len(chg_vals), 2) if chg_vals else 0.0,
        "squeeze_count": squeeze_count,
        "breakout_count": breakout_count,
    }

    top_items = evaluated[:top_n]
    chart_targets: List[Dict[str, Any]] = list(top_items)
    seen_chart = {x["symbol"] for x in chart_targets}
    for b_sym in benchmarks:
        if b_sym not in seen_chart:
            found = next((x for x in evaluated if x["symbol"] == b_sym), None)
            if found:
                chart_targets.append(found)
                seen_chart.add(b_sym)

    # Prune stale chart files from prior runs
    for fname in os.listdir(charts_dir):
        if fname.endswith(".json") and fname[:-5] not in seen_chart:
            try:
                os.remove(os.path.join(charts_dir, fname))
            except OSError:
                pass

    # Fetch informational Google News RSS headlines (decoupled from scoring)
    market_news = fetch_market_google_news(limit=10, days=3)
    coin_news_map: Dict[str, List[Dict[str, object]]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        news_futures = {
            pool.submit(fetch_coin_google_news, item["symbol"], 4, 7): item["symbol"]
            for item in chart_targets
        }
        for fut in concurrent.futures.as_completed(news_futures):
            sym = news_futures[fut]
            try:
                coin_news_map[sym] = fut.result() or []
            except Exception:
                coin_news_map[sym] = []

    # Export per-symbol chart JSONs
    for item in chart_targets:
        raw_bars = item.get("_bars") or {}
        chart_payload = {
            "symbol": item["symbol"],
            "pair": item["pair"],
            "price": item["price"],
            "structure": item["structure"],
            "levels": item["plan"],
            "news": coin_news_map.get(item["symbol"], []),
            "tfs": {
                tf: _serialize_tf_chart(raw_bars.get(tf) or [])
                for tf in ("1h", "4h", "1d")
            },
        }
        with open(os.path.join(charts_dir, f"{item['symbol']}.json"), "w", encoding="utf-8") as cf:
            json.dump(chart_payload, cf, separators=(",", ":"))

    # Strip raw bars before writing summary JSON
    public_results = []
    for item in top_items:
        row = {k: v for k, v in item.items() if k != "_bars"}
        row["news"] = coin_news_map.get(item["symbol"], [])
        public_results.append(row)

    bench_summary = [
        {
            "symbol": x["symbol"],
            "price": x["price"],
            "change_24h_pct": x["change_24h_pct"],
            "rsi14": x["metrics"]["rsi14"],
            "structure": x["structure"],
            "news": coin_news_map.get(x["symbol"], []),
        }
        for x in evaluated
        if x["symbol"] in benchmarks
    ]
    bench_summary.sort(key=lambda x: benchmarks.index(x["symbol"]))

    now_utc = datetime.now(timezone.utc)
    now_wib = now_utc.astimezone(WIB)

    payload = {
        "updated_utc": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
        "updated_wib": now_wib.strftime("%Y-%m-%d %H:%M WIB"),
        "data_source": "Gate.io Spot API v4 (USDT) + CoinGecko Market Cap + Google News RSS",
        "breadth": breadth,
        "benchmarks": bench_summary,
        "market_news": market_news,
        "results": public_results,
    }

    json_path = os.path.join(out_dir, "screener_latest.json")
    csv_path = os.path.join(out_dir, "screener_latest.csv")
    with open(json_path, "w", encoding="utf-8") as jf:
        json.dump(payload, jf, indent=2)
    _write_csv(csv_path, public_results)

    print(
        f"[pipeline] Done: scanned={scanned_count}, exported_top={len(public_results)}, "
        f"charts={len(chart_targets)}, out={out_dir}"
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Quantitative Spot USDT Technical Screener")
    parser.add_argument("--max-scan", type=int, default=90, help="Max USDT pairs to fetch & score")
    parser.add_argument("--top", type=int, default=20, help="Top N ranked pairs to export")
    parser.add_argument("--out", type=str, default="docs/data", help="Output directory")
    args = parser.parse_args()
    run_pipeline(max_scan=args.max_scan, top_n=args.top, out_dir=args.out)


if __name__ == "__main__":
    main()
