(() => {
  "use strict";

  const state = {
    payload: null,
    rows: [],
    benchmarks: [],
    filtered: [],
    sortKey: "score",
    sortDir: "desc",
    selectedSymbol: null,
    selectedTf: "1h",
    chartCache: new Map(),
    chart: null,
    candleSeries: null,
    volSeries: null,
    ema20Series: null,
    ema50Series: null,
    bbUpperSeries: null,
    bbLowerSeries: null,
    priceLines: [],
    resizeObserver: null,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function fmtPrice(v) {
    const n = Number(v);
    if (!Number.isFinite(n) || n <= 0) return "—";
    if (n >= 1000) return "$" + n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (n >= 10) return "$" + n.toFixed(3);
    if (n >= 1) return "$" + n.toFixed(4);
    if (n >= 0.01) return "$" + n.toFixed(5);
    if (n >= 0.0001) return "$" + n.toFixed(7);
    return "$" + n.toFixed(9);
  }

  function fmtVol(v) {
    const n = Number(v);
    if (!Number.isFinite(n) || n <= 0) return "—";
    if (n >= 1e9) return "$" + (n / 1e9).toFixed(2) + "B";
    if (n >= 1e6) return "$" + (n / 1e6).toFixed(1) + "M";
    if (n >= 1e3) return "$" + (n / 1e3).toFixed(0) + "K";
    return "$" + n.toFixed(0);
  }

  function fmtPct(v, digits = 2) {
    const n = Number(v);
    if (!Number.isFinite(n)) return "—";
    return (n > 0 ? "+" : "") + n.toFixed(digits) + "%";
  }

  function prettyStruct(code) {
    const labels = {
      BREAKOUT_EXPANSION: "Breakout",
      SQUEEZE_CONSOLIDATION: "BB Squeeze",
      EMA_PULLBACK: "EMA Pullback",
      TREND_CONTINUATION: "Trend",
      OVERSOLD_BOUNCE: "Bounce",
      RANGE_BOUND: "Range",
    };
    return labels[code] || code || "Range";
  }

  function safeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function initTabs() {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-tab");
        document.querySelectorAll(".tab-btn").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        document.querySelectorAll(".tab-panel").forEach((p) => {
          p.classList.toggle("active", p.id === "tab-" + target);
        });
        if (target === "screener" && state.chart) {
          const box = el("chart-container");
          if (box) state.chart.applyOptions({ width: box.clientWidth || 500 });
        }
      });
    });
  }

  function renderBreadth(payload) {
    const b = payload.breadth || {};
    el("updated-badge").textContent = payload.updated_wib || payload.updated_utc || "Updated";
    el("kpi-scanned").textContent = b.scanned_count ?? "—";
    el("kpi-ema50").textContent = Number.isFinite(Number(b.above_ema50_pct)) ? Number(b.above_ema50_pct).toFixed(1) + "%" : "—";
    el("kpi-rsi").textContent = Number.isFinite(Number(b.median_rsi14)) ? Number(b.median_rsi14).toFixed(1) : "—";
    el("kpi-squeeze").textContent = b.squeeze_count ?? "—";
    el("kpi-breakout").textContent = b.breakout_count ?? "—";
    const avgEl = el("kpi-avgchg");
    const avgVal = Number(b.avg_change_24h_pct);
    avgEl.textContent = fmtPct(avgVal, 2);
    avgEl.classList.toggle("pos", avgVal > 0);
    avgEl.classList.toggle("neg", avgVal < 0);

    if (payload.data_source) {
      el("meth-source").textContent = "Source: " + payload.data_source;
      el("footer-meta").textContent = "Updated " + (payload.updated_utc || "") + " · Auto-refresh every 6h";
    }
  }

  function renderBenchmarks(payload) {
    const strip = el("bench-strip");
    const items = Array.isArray(payload.benchmarks) ? payload.benchmarks : [];
    state.benchmarks = items;
    if (!items.length) {
      strip.innerHTML = "";
      return;
    }
    strip.innerHTML = items
      .map((item) => {
        const chg = Number(item.change_24h_pct);
        const cls = chg >= 0 ? "pos" : "neg";
        return `
          <button type="button" class="bench-chip" data-sym="${safeHtml(item.symbol)}">
            <span class="bench-sym">${safeHtml(item.symbol)}/USDT</span>
            <span class="mono">${fmtPrice(item.price)}</span>
            <span class="mono ${cls}">${fmtPct(chg)}</span>
            <span class="muted mono">RSI ${item.rsi14 ?? "—"}</span>
          </button>
        `;
      })
      .join("");
    strip.querySelectorAll(".bench-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const sym = chip.getAttribute("data-sym");
        if (sym) selectSymbol(sym, false);
      });
    });
  }

  function getSortValue(item, key) {
    const m = item.metrics || {};
    const pl = item.plan || {};
    switch (key) {
      case "symbol": return item.symbol || "";
      case "structure": return item.structure || "";
      case "rsi14": return Number(m.rsi14 ?? -1);
      case "adx14": return Number(m.adx14 ?? -1);
      case "rvol": return Number(m.rvol ?? -1);
      case "risk_pct": return Number(pl.risk_pct ?? 999);
      case "rank": return Number(item._rank ?? 999);
      default: return Number(item[key] ?? 0);
    }
  }

  function applyFilters() {
    const q = (el("search-input").value || "").trim().toUpperCase();
    const struct = el("structure-filter").value || "ALL";
    const minScore = Number(el("min-score").value || 0);
    el("min-score-val").textContent = String(minScore);

    let list = state.rows.filter((item) => {
      if (q && !String(item.symbol || "").toUpperCase().includes(q) && !String(item.pair || "").toUpperCase().includes(q)) {
        return false;
      }
      if (struct !== "ALL" && item.structure !== struct) return false;
      if (Number(item.score || 0) < minScore) return false;
      return true;
    });

    const dir = state.sortDir === "asc" ? 1 : -1;
    list.sort((a, b) => {
      const va = getSortValue(a, state.sortKey);
      const vb = getSortValue(b, state.sortKey);
      if (typeof va === "string" || typeof vb === "string") {
        return String(va).localeCompare(String(vb)) * dir;
      }
      return (va - vb) * dir;
    });

    state.filtered = list;
    renderTable();
  }

  function renderTable() {
    const body = el("table-body");
    el("row-count").textContent = state.filtered.length + " pairs";
    if (!state.filtered.length) {
      body.innerHTML = '<tr><td colspan="11" class="empty-cell">No pairs match the current filter criteria.</td></tr>';
      return;
    }

    body.innerHTML = state.filtered
      .map((item) => {
        const m = item.metrics || {};
        const pl = item.plan || {};
        const chg = Number(item.change_24h_pct || 0);
        const sc = Number(item.score || 0);
        const scCls = sc >= 75 ? "score-high" : sc >= 62 ? "score-mid" : "score-low";
        const selCls = item.symbol === state.selectedSymbol ? "selected" : "";
        return `
          <tr class="${selCls}" data-sym="${safeHtml(item.symbol)}">
            <td class="mono muted">${item._rank}</td>
            <td>
              <span class="sym-cell">
                <span class="tf4-dot ${item.tf4h_aligned ? "" : "off"}" title="4H Trend Aligned: ${item.tf4h_aligned ? "Yes" : "No"}"></span>
                <span>${safeHtml(item.symbol)}</span>
                <span class="muted" style="font-weight:400">/USDT</span>
              </span>
            </td>
            <td class="num mono">${fmtPrice(item.price)}</td>
            <td class="num mono ${chg >= 0 ? "pos" : "neg"}">${fmtPct(chg)}</td>
            <td class="num mono">${fmtVol(item.quote_volume_24h)}</td>
            <td class="num"><span class="score-pill mono ${scCls}">${sc.toFixed(1)}</span></td>
            <td><span class="struct-badge struct-${safeHtml(item.structure)}">${safeHtml(prettyStruct(item.structure))}</span></td>
            <td class="num mono">${m.rsi14 ?? "—"}</td>
            <td class="num mono">${m.adx14 ?? "—"}</td>
            <td class="num mono">${m.rvol != null ? Number(m.rvol).toFixed(2) + "x" : "—"}</td>
            <td class="num mono">${pl.risk_pct != null ? Number(pl.risk_pct).toFixed(1) + "%" : "—"}</td>
          </tr>
        `;
      })
      .join("");

    body.querySelectorAll("tr[data-sym]").forEach((tr) => {
      tr.addEventListener("click", () => {
        const sym = tr.getAttribute("data-sym");
        if (sym) selectSymbol(sym, true);
      });
    });
  }

  function ensureChart() {
    if (state.chart) return state.chart;
    const box = el("chart-container");
    if (!box || !window.LightweightCharts) return null;

    const chart = window.LightweightCharts.createChart(box, {
      width: box.clientWidth || 500,
      height: box.clientHeight || 310,
      layout: {
        background: { color: "#ffffff" },
        textColor: "#334155",
        fontFamily: "JetBrains Mono, monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "#f1f5f9" },
        horzLines: { color: "#f1f5f9" },
      },
      crosshair: { mode: window.LightweightCharts.CrosshairMode.Normal },
      rightPriceScale: { borderColor: "#e2e8f0" },
      timeScale: { borderColor: "#e2e8f0", timeVisible: true, secondsVisible: false },
    });

    state.candleSeries = chart.addCandlestickSeries({
      upColor: "#059669",
      downColor: "#dc2626",
      borderUpColor: "#059669",
      borderDownColor: "#dc2626",
      wickUpColor: "#059669",
      wickDownColor: "#dc2626",
    });

    state.volSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
      scaleMargins: { top: 0.8, bottom: 0 },
    });

    state.ema20Series = chart.addLineSeries({ color: "#2563eb", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
    state.ema50Series = chart.addLineSeries({ color: "#d97706", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
    state.bbUpperSeries = chart.addLineSeries({ color: "#64748b", lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false });
    state.bbLowerSeries = chart.addLineSeries({ color: "#64748b", lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false });

    chart.subscribeCrosshairMove((param) => {
      const hud = el("chart-hud");
      if (!param || !param.time || !param.seriesData) return;
      const bar = param.seriesData.get(state.candleSeries);
      if (!bar) return;
      hud.textContent = `O ${fmtPrice(bar.open)} H ${fmtPrice(bar.high)} L ${fmtPrice(bar.low)} C ${fmtPrice(bar.close)}`;
    });

    if (window.ResizeObserver) {
      state.resizeObserver = new ResizeObserver((entries) => {
        for (const entry of entries) {
          const w = Math.floor(entry.contentRect.width);
          if (w > 0) chart.applyOptions({ width: w });
        }
      });
      state.resizeObserver.observe(box);
    }

    state.chart = chart;
    return chart;
  }

  function clearPriceLines() {
    if (!state.candleSeries) return;
    state.priceLines.forEach((pl) => {
      try { state.candleSeries.removePriceLine(pl); } catch (_) {}
    });
    state.priceLines = [];
  }

  function applyChartData(chartData) {
    const chart = ensureChart();
    if (!chart || !chartData) return;
    const tfData = (chartData.tfs || {})[state.selectedTf] || {};
    const bars = Array.isArray(tfData.bars) ? tfData.bars : [];
    if (!bars.length) {
      state.candleSeries.setData([]);
      state.volSeries.setData([]);
      el("chart-hud").textContent = "No OHLCV bars for " + state.selectedTf.toUpperCase();
      return;
    }

    const showEma = el("ov-ema").checked;
    const showBb = el("ov-bb").checked;
    const showLevels = el("ov-levels").checked;

    const samplePrice = bars[bars.length - 1].close || 1;
    const precision = samplePrice >= 1000 ? 2 : samplePrice >= 1 ? 4 : samplePrice >= 0.01 ? 5 : 7;
    state.candleSeries.applyOptions({
      priceFormat: { type: "price", precision, minMove: Math.pow(10, -precision) },
    });

    state.candleSeries.setData(
      bars.map((b) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close }))
    );
    state.volSeries.setData(
      bars.map((b) => ({
        time: b.time,
        value: b.volume,
        color: b.close >= b.open ? "rgba(5, 150, 105, 0.28)" : "rgba(220, 38, 38, 0.28)",
      }))
    );

    state.ema20Series.setData(showEma ? bars.filter((b) => b.ema20 != null).map((b) => ({ time: b.time, value: b.ema20 })) : []);
    state.ema50Series.setData(showEma ? bars.filter((b) => b.ema50 != null).map((b) => ({ time: b.time, value: b.ema50 })) : []);
    state.bbUpperSeries.setData(showBb ? bars.filter((b) => b.bb_upper != null).map((b) => ({ time: b.time, value: b.bb_upper })) : []);
    state.bbLowerSeries.setData(showBb ? bars.filter((b) => b.bb_lower != null).map((b) => ({ time: b.time, value: b.bb_lower })) : []);

    clearPriceLines();
    const lv = chartData.levels || {};
    if (showLevels && lv.entry_mid) {
      const specs = [
        { price: lv.entry_mid, color: "#2563eb", title: "ENTRY" },
        { price: lv.stop_loss, color: "#dc2626", title: "SL" },
        { price: lv.tp1, color: "#059669", title: "TP1" },
        { price: lv.tp2, color: "#047857", title: "TP2" },
      ];
      specs.forEach((s) => {
        if (Number.isFinite(Number(s.price)) && Number(s.price) > 0) {
          state.priceLines.push(
            state.candleSeries.createPriceLine({
              price: Number(s.price),
              color: s.color,
              lineWidth: 1,
              lineStyle: 2,
              axisLabelVisible: true,
              title: s.title,
            })
          );
        }
      });
    }

    const last = bars[bars.length - 1];
    el("chart-hud").textContent = `${state.selectedTf.toUpperCase()} · O ${fmtPrice(last.open)} C ${fmtPrice(last.close)}`;
    chart.timeScale().fitContent();
  }

  function renderDetailNews(newsArr) {
    const list = el("detail-news-list");
    const cnt = el("detail-news-count");
    const items = Array.isArray(newsArr) ? newsArr : [];
    cnt.textContent = String(items.length);
    if (!items.length) {
      list.innerHTML = '<div class="muted" style="font-size:12px;">No recent Google News headlines matched for this asset.</div>';
      return;
    }
    list.innerHTML = items
      .map((n) => {
        const tsLabel = n.published_wib || n.published_utc || "";
        return `
          <div class="news-item">
            <a class="news-link" href="${safeHtml(n.url)}" target="_blank" rel="noopener noreferrer">${safeHtml(n.title)}</a>
            <div class="news-meta">
              <span class="news-source">${safeHtml(n.source || "Google News")}</span>
              ${tsLabel ? `<span class="mono">${safeHtml(tsLabel)}</span>` : ""}
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderNewsTab(payload) {
    const mGrid = el("market-news-grid");
    const mCount = el("market-news-count");
    const mNews = Array.isArray(payload.market_news) ? payload.market_news : [];
    mCount.textContent = mNews.length + " headlines";
    if (!mNews.length) {
      mGrid.innerHTML = '<div class="news-card muted">No recent market headlines available.</div>';
    } else {
      mGrid.innerHTML = mNews
        .map((n) => `
          <article class="news-card">
            <a class="news-link" href="${safeHtml(n.url)}" target="_blank" rel="noopener noreferrer">${safeHtml(n.title)}</a>
            <div class="news-meta">
              <span class="news-source">${safeHtml(n.source || "Google News")}</span>
              <span class="mono">${safeHtml(n.published_wib || n.published_utc || "")}</span>
            </div>
          </article>
        `)
        .join("");
    }

    const symSelect = el("news-symbol-filter");
    const allAssets = [];
    const seenSym = new Set();
    [...(state.rows || []), ...(state.benchmarks || [])].forEach((row) => {
      if (row && row.symbol && !seenSym.has(row.symbol)) {
        seenSym.add(row.symbol);
        allAssets.push(row);
      }
    });
    const currentVal = symSelect.value || "ALL";
    const opts = ['<option value="ALL">All Symbols</option>'];
    allAssets.forEach((a) => {
      if (Array.isArray(a.news) && a.news.length > 0) {
        opts.push(`<option value="${safeHtml(a.symbol)}">${safeHtml(a.symbol)}/USDT (${a.news.length})</option>`);
      }
    });
    symSelect.innerHTML = opts.join("");
    if ([...symSelect.options].some((o) => o.value === currentVal)) {
      symSelect.value = currentVal;
    }

    renderAssetNewsFeed(allAssets, symSelect.value || "ALL");
    symSelect.onchange = () => renderAssetNewsFeed(allAssets, symSelect.value || "ALL");
  }

  function renderAssetNewsFeed(allAssets, selectedSym) {
    const aGrid = el("asset-news-grid");
    const flat = [];
    allAssets.forEach((a) => {
      if (selectedSym !== "ALL" && a.symbol !== selectedSym) return;
      (Array.isArray(a.news) ? a.news : []).forEach((n) => {
        flat.push({ ...n, symbol: a.symbol });
      });
    });
    flat.sort((a, b) => Number(b.published_ts || 0) - Number(a.published_ts || 0));
    if (!flat.length) {
      aGrid.innerHTML = '<div class="news-card muted">No asset-specific Google News headlines matched.</div>';
      return;
    }
    aGrid.innerHTML = flat
      .slice(0, 40)
      .map((n) => `
        <article class="news-card">
          <a class="news-link" href="${safeHtml(n.url)}" target="_blank" rel="noopener noreferrer">${safeHtml(n.title)}</a>
          <div class="news-meta">
            <span class="news-sym-tag mono">${safeHtml(n.symbol)}</span>
            <span class="news-source">${safeHtml(n.source || "Google News")}</span>
            <span class="mono">${safeHtml(n.published_wib || n.published_utc || "")}</span>
          </div>
        </article>
      `)
      .join("");
  }

  function renderDetailCards(item, fallbackBench) {
    if (!item) {
      el("detail-score-total").textContent = "Benchmark";
      el("pillars-grid").innerHTML = '<div class="muted" style="grid-column:1/-1;font-size:12px;">Benchmark asset outside top 20 table — chart and ATR levels displayed above.</div>';
      el("plan-list").innerHTML = "";
      el("backtest-list").innerHTML = "";
      renderDetailNews(fallbackBench && fallbackBench.news);
      return;
    }

    const p = item.pillars || {};
    el("detail-score-total").textContent = `${Number(item.score || 0).toFixed(1)}/100`;
    const pillarSpecs = [
      ["Trend", p.trend],
      ["Momentum", p.momentum],
      ["Volatility", p.volatility],
      ["Liquidity", p.liquidity],
    ];
    el("pillars-grid").innerHTML = pillarSpecs
      .map(([name, val]) => {
        const v = Number(val || 0);
        const pct = Math.max(0, Math.min(100, (v / 25) * 100));
        return `
          <div class="pillar-row">
            <div class="pillar-label"><span>${name}</span><span class="mono">${v.toFixed(1)}/25</span></div>
            <div class="bar-track"><div class="bar-fill" style="width:${pct.toFixed(0)}%"></div></div>
          </div>
        `;
      })
      .join("");

    const pl = item.plan || {};
    el("plan-list").innerHTML = `
      <dt>Entry Zone</dt><dd>${fmtPrice(pl.entry_low)} – ${fmtPrice(pl.entry_high)}</dd>
      <dt>Stop Loss</dt><dd class="neg">${fmtPrice(pl.stop_loss)} (-${pl.risk_pct ?? "—"}%)</dd>
      <dt>TP1 (1.8R)</dt><dd class="pos">${fmtPrice(pl.tp1)}</dd>
      <dt>TP2 (3.0R)</dt><dd class="pos">${fmtPrice(pl.tp2)}</dd>
      <dt>TP3 (4.5R)</dt><dd class="pos">${fmtPrice(pl.tp3)}</dd>
    `;

    const bt = item.backtest_1h || {};
    const ret = Number(bt.total_return_pct || 0);
    el("backtest-list").innerHTML = `
      <dt>Total Trades</dt><dd>${bt.trades ?? 0} (${bt.wins ?? 0}W / ${bt.losses ?? 0}L)</dd>
      <dt>Win Rate</dt><dd>${bt.win_rate_pct ?? 0}%</dd>
      <dt>Profit Factor</dt><dd>${bt.profit_factor ?? 0}</dd>
      <dt>Total Return</dt><dd class="${ret >= 0 ? "pos" : "neg"}">${fmtPct(ret)}</dd>
      <dt>Max Drawdown</dt><dd class="neg">-${bt.max_drawdown_pct ?? 0}%</dd>
    `;
    renderDetailNews(item.news);
  }

  async function loadChart(sym) {
    if (state.chartCache.has(sym)) return state.chartCache.get(sym);
    const resp = await fetch(`./data/charts/${encodeURIComponent(sym)}.json`, { cache: "no-store" });
    if (!resp.ok) throw new Error("Chart HTTP " + resp.status);
    const data = await resp.json();
    state.chartCache.set(sym, data);
    return data;
  }

  async function selectSymbol(sym, highlightRow) {
    state.selectedSymbol = sym;
    if (highlightRow) renderTable();
    const item = state.rows.find((r) => r.symbol === sym) || null;
    const bench = state.benchmarks.find((b) => b.symbol === sym) || null;
    el("detail-symbol").textContent = `${sym}/USDT`;
    if (item) {
      el("detail-grade").textContent = "Grade " + (item.grade || "C");
      el("detail-structure").textContent = prettyStruct(item.structure);
      el("detail-structure").className = "struct-badge struct-" + (item.structure || "RANGE_BOUND");
      el("detail-price-line").textContent = `${fmtPrice(item.price)} · 24H ${fmtPct(item.change_24h_pct)} · Vol ${fmtVol(item.quote_volume_24h)}`;
    } else {
      el("detail-grade").textContent = "BENCH";
      el("detail-structure").textContent = "Spot Benchmark";
      el("detail-structure").className = "struct-badge";
      el("detail-price-line").textContent = "Gate.io Spot USDT";
    }
    renderDetailCards(item, bench);

    try {
      const data = await loadChart(sym);
      if (state.selectedSymbol === sym) {
        applyChartData(data);
        if ((!item || !Array.isArray(item.news) || !item.news.length) && Array.isArray(data.news) && data.news.length) {
          renderDetailNews(data.news);
        }
      }
    } catch (err) {
      el("chart-hud").textContent = "Chart unavailable";
      console.error(err);
    }
  }

  function wireControls() {
    el("search-input").addEventListener("input", applyFilters);
    el("structure-filter").addEventListener("change", applyFilters);
    el("min-score").addEventListener("input", applyFilters);

    document.querySelectorAll("#screener-table thead th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.getAttribute("data-sort");
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === "desc" ? "asc" : "desc";
        } else {
          state.sortKey = key;
          state.sortDir = key === "symbol" || key === "rank" || key === "risk_pct" ? "asc" : "desc";
        }
        applyFilters();
      });
    });

    document.querySelectorAll(".tf-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.selectedTf = btn.getAttribute("data-tf") || "1h";
        document.querySelectorAll(".tf-btn").forEach((b) => b.classList.toggle("active", b === btn));
        if (state.selectedSymbol) {
          try {
            const data = await loadChart(state.selectedSymbol);
            applyChartData(data);
          } catch (err) {
            console.error(err);
          }
        }
      });
    });

    ["ov-ema", "ov-bb", "ov-levels"].forEach((id) => {
      el(id).addEventListener("change", () => {
        if (state.selectedSymbol && state.chartCache.has(state.selectedSymbol)) {
          applyChartData(state.chartCache.get(state.selectedSymbol));
        }
      });
    });
  }

  async function boot() {
    initTabs();
    wireControls();
    try {
      const resp = await fetch("./data/screener_latest.json", { cache: "no-store" });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const payload = await resp.json();
      state.payload = payload;
      state.rows = (Array.isArray(payload.results) ? payload.results : []).map((item, idx) => ({
        ...item,
        _rank: idx + 1,
      }));
      renderBreadth(payload);
      renderBenchmarks(payload);
      renderNewsTab(payload);
      applyFilters();
      if (state.rows.length > 0) {
        await selectSymbol(state.rows[0].symbol, true);
      }
    } catch (err) {
      el("table-body").innerHTML = '<tr><td colspan="11" class="empty-cell">Failed to load screener dataset.</td></tr>';
      el("updated-badge").textContent = "Load error";
      console.error(err);
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
