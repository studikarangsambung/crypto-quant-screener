# Crypto Quant Screener

Pure technical and market-structure quantitative screener for liquid spot `*_USDT` pairs. Built with **Python 3.12+ standard library only** (zero external runtime dependencies) and served as a static institutional-style dashboard on GitHub Pages.

- **Live Dashboard:** https://studikarangsambung.github.io/crypto-quant-screener/
- **CSV Export:** `./docs/data/screener_latest.csv`
- **Automated Schedule:** Every 6 hours (`15 */6 * * *` UTC) via GitHub Actions

## Architecture

```mermaid
flowchart LR
    A[GitHub Actions\nEvery 6 Hours] --> B[Gate.io Spot API v4\nTickers + 1H/4H/1D OHLCV]
    A --> C[CoinGecko Markets API\nOptional Market Cap]
    A --> N[Google News RSS\nMarket & Asset Headlines]
    B --> D[Technical Indicator Engine\nEMA · RSI · BB · MACD · ATR · ADX · RVOL]
    C --> D
    D --> E[4-Pillar Scorer\n0-100 Transparent Rubric]
    E --> F[ATR Risk Plan &\nCausal Walk-Forward Backtest]
    F --> G[Static JSON / CSV / Charts\ndocs/data/]
    N --> G
    G --> H[GitHub Pages\nLight Quant Dashboard]
```

## Four-Pillar Scoring Model (0–100)

| Pillar | Weight | Metrics |
| :--- | :---: | :--- |
| **Trend** | 0–25 | EMA-20 / EMA-50 / EMA-200 alignment (1H), 4H higher-timeframe trend check, Wilder ADX-14 (+DI vs -DI) |
| **Momentum** | 0–25 | Wilder RSI-14 sweet spot (50–66 optimal, overbought/oversold penalties), MACD (12, 26, 9) histogram & crossovers |
| **Volatility** | 0–25 | Bollinger Bands (20, 2.0) squeeze percentile & %B position, healthy ATR-14% range |
| **Liquidity** | 0–25 | 24H quote volume tier, relative volume (RVOL), Volume Z-score, bid-ask spread tightness |

## Price Structure Classification

- `BREAKOUT_EXPANSION` — Price clears 20-bar high or upper Bollinger Band with RVOL ≥ 1.25x
- `SQUEEZE_CONSOLIDATION` — Bandwidth in bottom 25th percentile over 60 bars (≥ 0.8% floor)
- `EMA_PULLBACK` — Retracement near rising EMA-20 within an active uptrend
- `TREND_CONTINUATION` — Price > EMA-20 > EMA-50 with ADX-14 ≥ 20
- `OVERSOLD_BOUNCE` — Stabilization bounce from RSI-14 ≤ 38
- `RANGE_BOUND` — Neutral sideways structure

## ATR Execution Plan & Causal Backtest

- **Entry Zone:** Anchored near `min(close, EMA20) - 0.55 × ATR` to `close + 0.08 × ATR` (never chases far above spot).
- **Stop Loss:** `Entry Mid - 1.8 × ATR(14)` bounded to 2.5%–12.0% risk distance.
- **Take Profit:** `TP1 = 1.8R`, `TP2 = 3.0R`, `TP3 = 4.5R`.
- **Backtest Engine:** Causal bar-by-bar simulation (signal evaluated at bar `t` close, entered at bar `t+1` open, `0.2%` round-trip fee, conservative Stop-Loss-before-Take-Profit ordering).

## Local Usage

```bash
# Run unit tests
python -m unittest discover -s tests -v

# Execute screener pipeline (outputs docs/data/)
python -m src.pipeline --max-scan 90 --top 20 --out docs/data

# Preview dashboard locally
python -m http.server 8080 --directory docs
```

## Google News Feed (Informational)

- Fetches recent crypto market headlines and per-asset headlines from **Google News RSS** (`src/news_feed.py`) with SEO-spam filtering and deduplication.
- Displayed inside the selected asset detail panel and in the dedicated **Google News** tab with symbol filtering.
- Strictly informational: headlines do **not** modify the 0–100 quantitative score.

## Disclaimer

For quantitative research and educational analysis only. Not financial advice.
