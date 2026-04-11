/**
 * Finalto Risk Dashboard — frontend logic.
 *
 * PnL Curve and Spread Revenue use TradingView's lightweight-charts for a
 * professional trading terminal experience (crosshair, smooth scroll, pan,
 * scroll-zoom, "scroll to realtime" button).
 *
 * Client Yield (bar) and PnL Attribution (pie) still use Plotly.js.
 *
 * The server sends a full "snapshot" on first connect, then lightweight
 * "delta" messages. Charts update incrementally; DOM nodes update in-place.
 */

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------
// Finalto brand: #2ea3f2 (primary), #0ea5e9 (accent teal), #10b981 (green), #f43f5e (red)
const BRAND = "#2ea3f2";
const ACCENT = "#0ea5e9";

const TV_CHART_OPTIONS = {
  autoSize: true,
  layout: {
    background: { type: "solid", color: "transparent" },
    textColor: "#8ba4be",
    fontSize: 12,
    fontFamily: "'Inter', sans-serif",
  },
  grid: {
    vertLines: { color: "rgba(46,163,242,0.06)" },
    horzLines: { color: "rgba(46,163,242,0.06)" },
  },
  crosshair: {
    mode: LightweightCharts.CrosshairMode.Normal,
    vertLine: { labelBackgroundColor: BRAND },
    horzLine: { labelBackgroundColor: BRAND },
  },
  rightPriceScale: {
    borderColor: "rgba(46,163,242,0.12)",
    scaleMargins: { top: 0.1, bottom: 0.1 },
  },
  timeScale: {
    borderColor: "rgba(46,163,242,0.12)",
    timeVisible: true,
    secondsVisible: false,
    rightOffset: 5,
  },
};

const PLOTLY_LAYOUT = {
  paper_bgcolor: "transparent",
  plot_bgcolor: "transparent",
  font: { color: "#f8fafc", size: 12, family: "'Inter', sans-serif" },
  margin: { l: 50, r: 20, t: 10, b: 40 },
  xaxis: { gridcolor: "rgba(255,255,255,0.05)", linecolor: "rgba(255,255,255,0.05)" },
  yaxis: { gridcolor: "rgba(255,255,255,0.05)", linecolor: "rgba(255,255,255,0.05)" },
  showlegend: false,
};

const PLOTLY_CONFIG = {
  responsive: true,
  displayModeBar: "hover",
  scrollZoom: true,
  modeBarButtonsToRemove: ["lasso2d", "select2d", "toImage", "sendDataToCloud"],
};

// ---------------------------------------------------------------------------
// State — TradingView charts
// ---------------------------------------------------------------------------
let pnlChart = null;
let pnlTotalSeries = null;
let pnlRealizedSeries = null;
let spreadChart = null;
let spreadSeries = null;

// Persistent DOM refs
const positionRows = {};
const quoteTiles = {};
let tradeFeedItems = [];

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function formatCurrency(val) {
  const sign = val >= 0 ? "+" : "";
  return sign + val.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function epochToTime(epoch) {
  return new Date(epoch * 1000).toLocaleTimeString("en-GB", { hour12: false });
}

function setKpi(id, value, coloured) {
  const el = document.getElementById(id);
  if (coloured === undefined) {
    el.textContent = typeof value === "number" ? value.toLocaleString() : value;
    el.className = "kpi-value";
  } else {
    el.textContent = formatCurrency(value);
    el.className = "kpi-value " + (value >= 0 ? "positive" : "negative");
  }
}

function colorClass(val) {
  return val >= 0 ? "positive" : "negative";
}

/**
 * Deduplicate time-series points by flooring to integer seconds.
 * lightweight-charts needs strictly increasing time; at 4 Hz we get
 * multiple points per second, so keep only the last value per second.
 */
function dedupeBySecond(pairs) {
  const result = [];
  for (const [ts, val] of pairs) {
    const t = Math.floor(ts);
    if (result.length > 0 && result[result.length - 1].time === t) {
      result[result.length - 1].value = val;
    } else {
      result.push({ time: t, value: val });
    }
  }
  return result;
}

// ---------------------------------------------------------------------------
// TradingView legend overlay (shows values on crosshair hover)
// ---------------------------------------------------------------------------
function createLegend(container, items) {
  const legend = document.createElement("div");
  legend.className = "tv-legend";

  const refs = items.map(({ label, color }) => {
    const item = document.createElement("div");
    item.className = "tv-legend-item";

    const swatch = document.createElement("span");
    swatch.className = "tv-legend-swatch";
    swatch.style.background = color;

    const text = document.createElement("span");
    text.textContent = label + ": ";
    text.style.color = "#8ba4be";

    const valueEl = document.createElement("span");
    valueEl.className = "tv-legend-value";
    valueEl.style.color = color;
    valueEl.textContent = "--";

    item.appendChild(swatch);
    item.appendChild(text);
    item.appendChild(valueEl);
    legend.appendChild(item);
    return valueEl;
  });

  container.appendChild(legend);
  return refs;
}

// ---------------------------------------------------------------------------
// TradingView chart: PnL Curve
// ---------------------------------------------------------------------------
function initPnlTvChart(pnlHistory, realizedHistory) {
  const container = document.getElementById("chart-pnl");
  container.innerHTML = "";

  pnlChart = LightweightCharts.createChart(container, TV_CHART_OPTIONS);

  pnlTotalSeries = pnlChart.addAreaSeries({
    topColor: "rgba(46, 163, 242, 0.3)",
    bottomColor: "rgba(46, 163, 242, 0.0)",
    lineColor: BRAND,
    lineWidth: 2,
    crosshairMarkerRadius: 4,
    priceFormat: { type: "price", precision: 2, minMove: 0.01 },
  });

  pnlRealizedSeries = pnlChart.addLineSeries({
    color: "#10b981",
    lineWidth: 2,
    lineStyle: LightweightCharts.LineStyle.Dashed,
    crosshairMarkerRadius: 3,
    priceFormat: { type: "price", precision: 2, minMove: 0.01 },
  });

  const pnlData = dedupeBySecond(pnlHistory);
  const realData = dedupeBySecond(realizedHistory);

  pnlTotalSeries.setData(pnlData);
  pnlRealizedSeries.setData(realData);
  pnlChart.timeScale().fitContent();

  // Legend overlay
  const parentContainer = container.closest(".chart-container");
  const [totalEl, realEl] = createLegend(parentContainer, [
    { label: "Total PnL", color: BRAND },
    { label: "Realized", color: "#10b981" },
  ]);

  pnlChart.subscribeCrosshairMove((param) => {
    if (!param.time) {
      totalEl.textContent = "--";
      realEl.textContent = "--";
      return;
    }
    const totalData = param.seriesData.get(pnlTotalSeries);
    const realData = param.seriesData.get(pnlRealizedSeries);
    totalEl.textContent = totalData ? formatCurrency(totalData.value) : "--";
    realEl.textContent = realData ? formatCurrency(realData.value) : "--";
  });
}

// ---------------------------------------------------------------------------
// TradingView chart: Spread Revenue
// ---------------------------------------------------------------------------
function initSpreadTvChart(spreadHistory) {
  const container = document.getElementById("chart-spread");
  container.innerHTML = "";

  spreadChart = LightweightCharts.createChart(container, TV_CHART_OPTIONS);

  spreadSeries = spreadChart.addAreaSeries({
    topColor: "rgba(14, 165, 233, 0.3)",
    bottomColor: "rgba(14, 165, 233, 0.0)",
    lineColor: ACCENT,
    lineWidth: 2,
    crosshairMarkerRadius: 4,
    priceFormat: { type: "price", precision: 2, minMove: 0.01 },
  });

  const data = dedupeBySecond(spreadHistory);
  spreadSeries.setData(data);
  spreadChart.timeScale().fitContent();

  // Legend overlay
  const parentContainer = container.closest(".chart-container");
  const [revenueEl] = createLegend(parentContainer, [
    { label: "Revenue", color: ACCENT },
  ]);

  spreadChart.subscribeCrosshairMove((param) => {
    if (!param.time) {
      revenueEl.textContent = "--";
      return;
    }
    const d = param.seriesData.get(spreadSeries);
    revenueEl.textContent = d ? formatCurrency(d.value) : "--";
  });
}

// ---------------------------------------------------------------------------
// TradingView incremental updates
// ---------------------------------------------------------------------------
function updatePnlTv(ts, totalPnl, realized) {
  const t = Math.floor(ts);
  pnlTotalSeries.update({ time: t, value: totalPnl });
  pnlRealizedSeries.update({ time: t, value: realized });
}

function updateSpreadTv(ts, spreadVal) {
  const t = Math.floor(ts);
  spreadSeries.update({ time: t, value: spreadVal });
}

// ---------------------------------------------------------------------------
// Plotly: Client Yield (bar) and PnL Attribution (pie) — unchanged
// ---------------------------------------------------------------------------
function initBarChart(clientPnl) {
  const ids = Object.keys(clientPnl).sort();
  const vals = ids.map(c => clientPnl[c]);
  const colors = vals.map(v => v >= 0 ? "#10b981" : "#f43f5e");

  Plotly.newPlot("chart-client-yield", [
    { x: ids, y: vals, type: "bar", marker: { color: colors },
      hovertemplate: "%{x}<br>PnL: %{y:,.2f}<extra></extra>" },
  ], {
    ...PLOTLY_LAYOUT,
    yaxis: { ...PLOTLY_LAYOUT.yaxis, title: "PnL (our perspective)" },
  }, PLOTLY_CONFIG);
}

function initPieChart(instrumentPnl) {
  const instruments = Object.keys(instrumentPnl).sort();
  const vals = instruments.map(s => Math.abs(instrumentPnl[s]));
  const labels = instruments.map(s => {
    const v = instrumentPnl[s];
    return s + " (" + (v >= 0 ? "+" : "") + v.toFixed(0) + ")";
  });

  Plotly.newPlot("chart-instrument-pnl", [
    { labels, values: vals, type: "pie", hole: 0.45,
      textinfo: "label+percent", textfont: { size: 12, family: "'Inter', sans-serif", color: "#f8fafc" },
      hovertemplate: "%{label}<br>Abs PnL: %{value:,.2f}<extra></extra>",
      marker: { colors: ["#2ea3f2", "#10b981", "#f59e0b", "#f43f5e", "#0ea5e9", "#06b6d4"] } },
  ], {
    ...PLOTLY_LAYOUT,
    margin: { l: 20, r: 20, t: 10, b: 20 },
  }, PLOTLY_CONFIG);
}

function updateBarChart(clientPnl) {
  const ids = Object.keys(clientPnl).sort();
  const vals = ids.map(c => clientPnl[c]);
  const colors = vals.map(v => v >= 0 ? "#10b981" : "#f43f5e");
  Plotly.restyle("chart-client-yield", {
    x: [ids], y: [vals], "marker.color": [colors],
  }, [0]);
}

function updatePieChart(instrumentPnl) {
  const instruments = Object.keys(instrumentPnl).sort();
  const vals = instruments.map(s => Math.abs(instrumentPnl[s]));
  const labels = instruments.map(s => {
    const v = instrumentPnl[s];
    return s + " (" + (v >= 0 ? "+" : "") + v.toFixed(0) + ")";
  });
  Plotly.restyle("chart-instrument-pnl", {
    labels: [labels], values: [vals],
  }, [0]);
}

// ---------------------------------------------------------------------------
// DOM: Position table (in-place updates)
// ---------------------------------------------------------------------------
function updatePositionTable(positions) {
  const tbody = document.querySelector("#position-table tbody");
  for (const p of positions) {
    let row = positionRows[p.symbol];
    if (!row) {
      row = document.createElement("tr");
      row.innerHTML = "<td></td><td></td><td></td><td></td><td></td><td></td>";
      tbody.appendChild(row);
      positionRows[p.symbol] = row;
    }
    const cells = row.children;
    cells[0].textContent = p.symbol;
    cells[1].textContent = p.net_qty.toLocaleString();
    cells[1].className = colorClass(p.net_qty);
    cells[2].textContent = p.avg_entry.toFixed(5);
    cells[3].textContent = p.mid.toFixed(5);
    cells[4].textContent = formatCurrency(p.unrealized);
    cells[4].className = colorClass(p.unrealized);
    cells[5].textContent = formatCurrency(p.realized);
    cells[5].className = colorClass(p.realized);
  }
}

// ---------------------------------------------------------------------------
// DOM: Live quotes (in-place updates)
// ---------------------------------------------------------------------------
function updateQuotes(quotes) {
  const row = document.getElementById("quotes-row");
  for (const [sym, q] of Object.entries(quotes).sort()) {
    const decimals = sym.includes("JPY") ? 3 : 5;
    let tile = quoteTiles[sym];
    const currentMid = (q.bid + q.ask) / 2;
    if (!tile) {
      const el = document.createElement("div");
      el.className = "quote-tile";
      el.innerHTML =
        '<div class="symbol">' + sym + '</div>' +
        '<div class="prices"><span class="bid"></span><span class="ask"></span></div>';
      row.appendChild(el);
      quoteTiles[sym] = {
        el: el,
        bidEl: el.querySelector(".bid"),
        askEl: el.querySelector(".ask"),
        lastMid: currentMid
      };
      tile = quoteTiles[sym];
    }
    
    // flash up/down if mid price changed
    if (tile.lastMid !== undefined) {
      let diff = currentMid - tile.lastMid;
      if (Math.abs(diff) > 0.000001) {
        tile.el.classList.remove("flash-up", "flash-down");
        void tile.el.offsetWidth; // trigger reflow
        tile.el.classList.add(diff > 0 ? "flash-up" : "flash-down");
      }
    }
    tile.lastMid = currentMid;
    tile.bidEl.textContent = q.bid.toFixed(decimals);
    tile.askEl.textContent = q.ask.toFixed(decimals);
  }
}

// ---------------------------------------------------------------------------
// DOM: Trade feed (append new trades only)
// ---------------------------------------------------------------------------
function initTradeFeed(trades) {
  const feed = document.getElementById("trade-feed");
  feed.innerHTML = "";
  tradeFeedItems = [];
  for (let i = trades.length - 1; i >= 0; i--) {
    appendTradeRow(feed, trades[i], false);
  }
}

function appendNewTrades(newTrades) {
  if (!newTrades || newTrades.length === 0) return;
  const feed = document.getElementById("trade-feed");
  for (let i = newTrades.length - 1; i >= 0; i--) {
    appendTradeRow(feed, newTrades[i], true);
  }
  while (feed.children.length > 200) {
    feed.removeChild(feed.lastChild);
  }
}

function appendTradeRow(feed, t, prepend) {
  if (tradeFeedItems.includes(t.id)) return;
  tradeFeedItems.push(t.id);
  if (tradeFeedItems.length > 300) tradeFeedItems = tradeFeedItems.slice(-200);

  const cls = t.side === "BUY" ? "buy" : "sell";
  const div = document.createElement("div");
  div.className = "trade-row" + (prepend ? " new-trade" : "");
  div.innerHTML =
    "<span>" + epochToTime(t.ts) + "</span>" +
    "<span>" + t.client + "</span>" +
    "<span>" + t.symbol + "</span>" +
    '<span class="' + cls + '">' + t.side + "</span>" +
    "<span>" + t.qty.toLocaleString() + "</span>" +
    "<span>" + t.price.toFixed(5) + "</span>";

  if (prepend) {
    feed.insertBefore(div, feed.firstChild);
    // Remove class after animation
    setTimeout(() => { div.classList.remove("new-trade"); }, 1000);
  } else {
    feed.appendChild(div);
  }
}

// ---------------------------------------------------------------------------
// Message handlers
// ---------------------------------------------------------------------------
function handleSnapshot(data) {
  initPnlTvChart(data.pnl_history, data.realized_history);
  initSpreadTvChart(data.spread_history);
  initBarChart(data.client_pnl);
  initPieChart(data.instrument_pnl);
  updatePositionTable(data.positions);
  updateQuotes(data.quotes);
  initTradeFeed(data.recent_trades);
}

function handleDelta(data) {
  updatePnlTv(data.ts, data.total_pnl, data.total_realized);
  updateSpreadTv(data.ts, data.total_spread_revenue);
  updateBarChart(data.client_pnl);
  updatePieChart(data.instrument_pnl);
  updatePositionTable(data.positions);
  updateQuotes(data.quotes);
  appendNewTrades(data.new_trades);
}

// ---------------------------------------------------------------------------
// WebSocket with auto-reconnect
// ---------------------------------------------------------------------------
function cleanupState() {
  if (pnlChart) { pnlChart.remove(); pnlChart = null; }
  if (spreadChart) { spreadChart.remove(); spreadChart = null; }
  Object.keys(positionRows).forEach(k => delete positionRows[k]);
  Object.keys(quoteTiles).forEach(k => delete quoteTiles[k]);
  document.querySelector("#position-table tbody").innerHTML = "";
  document.getElementById("quotes-row").innerHTML = "";
  // Remove any leftover legend overlays
  document.querySelectorAll(".tv-legend").forEach(el => el.remove());
  tradeFeedItems = [];
}

function connect() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(proto + "//" + location.host + "/ws");
  const statusEl = document.getElementById("status");

  ws.onopen = function () {
    statusEl.textContent = "Connected";
    statusEl.className = "status connected";
  };

  ws.onclose = function () {
    statusEl.textContent = "Reconnecting...";
    statusEl.className = "status disconnected";
    cleanupState();
    setTimeout(connect, 2000);
  };

  ws.onerror = function () { ws.close(); };

  ws.onmessage = function (event) {
    const data = JSON.parse(event.data);

    setKpi("kpi-pnl", data.total_pnl, true);
    setKpi("kpi-realized", data.total_realized, true);
    setKpi("kpi-unrealized", data.total_unrealized, true);
    setKpi("kpi-spread", data.total_spread_revenue, true);
    setKpi("kpi-trades", data.trade_count);

    if (data.type === "snapshot") {
      handleSnapshot(data);
    } else {
      handleDelta(data);
    }
  };
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------
connect();
