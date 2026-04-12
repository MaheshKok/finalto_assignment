/**
 * Finalto Risk Dashboard — frontend logic.
 *
 * PnL Curve and Spread Revenue use uPlot (MIT-licensed, no watermark) for
 * real-time time-series with crosshair, pan, zoom, and incremental updates.
 *
 * Client Yield (bar) and PnL Attribution (donut) use Plotly.js.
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
const GREEN = "#10b981";
const AXIS_COLOR = "#8ba4be";
const GRID_COLOR = "rgba(46,163,242,0.06)";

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
// State — uPlot charts
// ---------------------------------------------------------------------------
let pnlChart = null;
let spreadChart = null;
let pnlPanZoom = null;      // controller with .state.frozen
let spreadPanZoom = null;

// uPlot stores data as column arrays: [xs, y1s, y2s, ...]
// We keep these as plain arrays so we can push new points cheaply.
let pnlData = [[], [], []];      // [timestamps, total, realized]
let spreadData = [[], []];        // [timestamps, revenue]

// Persistent DOM refs
const positionRows = {};
const quoteTiles = {};
let tradeFeedItems = [];

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function formatCurrency(val) {
  if (val == null || isNaN(val)) return "--";
  const sign = val >= 0 ? "+" : "";
  return sign + val.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function formatTime(epoch) {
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
 * Deduplicate [ts, val] pairs into uPlot columns keyed by integer second.
 * If the same second appears twice, the later value wins.
 * Returns [xs, ys] with xs strictly increasing in seconds.
 */
function toColumns(pairs) {
  const xs = [];
  const ys = [];
  let lastT = -1;
  for (const [ts, val] of pairs) {
    const t = Math.floor(ts);
    if (t === lastT) {
      ys[ys.length - 1] = val;
    } else {
      xs.push(t);
      ys.push(val);
      lastT = t;
    }
  }
  return [xs, ys];
}

// ---------------------------------------------------------------------------
// Y-axis range calculator
//
// Fix for "initial y-axis rescale pop":
// We pad the auto-calculated [min, max] by a fraction of the range. When the
// range is very tight (first few seconds of data), we enforce a minimum span
// so the chart doesn't look like a single flat line that then suddenly
// rescales. As more data arrives, the natural range overtakes the minimum
// span and the chart adapts smoothly.
// ---------------------------------------------------------------------------
function paddedYRange(minSpan, padPct) {
  return (self, dataMin, dataMax) => {
    if (dataMin == null || dataMax == null) return [0, 1];
    let min = dataMin;
    let max = dataMax;
    const span = max - min;
    if (span < minSpan) {
      const mid = (min + max) / 2;
      min = mid - minSpan / 2;
      max = mid + minSpan / 2;
    }
    const pad = (max - min) * padPct;
    return [min - pad, max + pad];
  };
}

// ---------------------------------------------------------------------------
// Pan/Zoom plugin for uPlot
//
// Adds TradingView-style interaction on each chart:
//   - Plot area: drag (left button) pans the x-axis; wheel zooms x centered
//     on the cursor; double-click resets to auto-follow mode.
//   - Y-axis strip (left of plot): wheel zooms the y-axis vertically.
//   - Top-right buttons (+/−): zoom x in / out around the current centre.
//
// While the user has panned or zoomed, a `frozen` flag flips to true so
// setData() calls preserve the user's view instead of auto-fitting to all
// data. Double-click or the reset button clears the flag.
// ---------------------------------------------------------------------------
function createPanZoomController() {
  const state = { frozen: false };

  const plugin = {
    hooks: {
      ready: (u) => {
        const over = u.over;
        over.style.cursor = "grab";

        const freeze = () => { state.frozen = true; };

        const zoomX = (factor, anchorClientX) => {
          freeze();
          const rect = over.getBoundingClientRect();
          let anchorVal;
          if (
            anchorClientX != null &&
            anchorClientX >= rect.left && anchorClientX <= rect.right
          ) {
            anchorVal = u.posToVal(anchorClientX - rect.left, "x");
          } else {
            anchorVal = (u.scales.x.min + u.scales.x.max) / 2;
          }
          const xMin = u.scales.x.min;
          const xMax = u.scales.x.max;
          const range = xMax - xMin;
          const newRange = range * factor;
          const leftPct = (anchorVal - xMin) / range;
          const newMin = anchorVal - leftPct * newRange;
          const newMax = newMin + newRange;
          u.setScale("x", { min: newMin, max: newMax });
        };

        const zoomY = (factor) => {
          freeze();
          const yMin = u.scales.y.min;
          const yMax = u.scales.y.max;
          const mid = (yMin + yMax) / 2;
          const range = yMax - yMin;
          const newRange = range * factor;
          u.setScale("y", {
            min: mid - newRange / 2,
            max: mid + newRange / 2,
          });
        };

        // --- Plot area: wheel (x), drag (x-pan), dblclick (reset) ---
        over.addEventListener("wheel", (e) => {
          e.preventDefault();
          zoomX(e.deltaY < 0 ? 0.8 : 1.25, e.clientX);
        }, { passive: false });

        over.addEventListener("mousedown", (e) => {
          if (e.button !== 0 || e.shiftKey || e.ctrlKey || e.metaKey) return;
          e.preventDefault();
          freeze();

          const rect = over.getBoundingClientRect();
          const startClientX = e.clientX;
          const startXMin = u.scales.x.min;
          const startXMax = u.scales.x.max;
          const unitsPerPx = (startXMax - startXMin) / rect.width;

          over.style.cursor = "grabbing";

          const onMove = (ev) => {
            const dx = (ev.clientX - startClientX) * unitsPerPx;
            u.setScale("x", { min: startXMin - dx, max: startXMax - dx });
          };
          const onUp = () => {
            over.style.cursor = "grab";
            document.removeEventListener("mousemove", onMove);
            document.removeEventListener("mouseup", onUp);
          };
          document.addEventListener("mousemove", onMove);
          document.addEventListener("mouseup", onUp);
        });

        over.addEventListener("dblclick", (e) => {
          e.preventDefault();
          state.frozen = false;
          u.setScale("x", { min: null, max: null });
          u.setScale("y", { min: null, max: null });
        });

        // --- Y-axis strip: wheel zooms y vertically ---
        u.root.addEventListener("wheel", (e) => {
          const plotRect = over.getBoundingClientRect();
          // anywhere left of the plot area counts as the y-axis strip
          if (e.clientX >= plotRect.left) return;
          e.preventDefault();
          zoomY(e.deltaY < 0 ? 0.8 : 1.25);
        }, { passive: false });

        // Visual hint that the y-axis is interactive
        for (const ax of u.root.querySelectorAll(".u-axis")) {
          const axRect = ax.getBoundingClientRect();
          if (axRect.right <= over.getBoundingClientRect().left + 1) {
            ax.style.cursor = "ns-resize";
          }
        }

        // --- +/− zoom buttons (top-right overlay) ---
        const controls = document.createElement("div");
        controls.className = "chart-controls";

        const makeBtn = (label, title, onClick) => {
          const b = document.createElement("button");
          b.type = "button";
          b.textContent = label;
          b.title = title;
          b.addEventListener("click", (e) => {
            e.stopPropagation();
            onClick();
          });
          return b;
        };

        controls.appendChild(makeBtn("−", "Zoom out", () => zoomX(1.4)));
        controls.appendChild(makeBtn("+", "Zoom in", () => zoomX(0.7)));
        u.root.appendChild(controls);
      },
    },
  };

  return { plugin, state };
}

// ---------------------------------------------------------------------------
// Legend overlay — shown top-left of each chart, updated on cursor move
// ---------------------------------------------------------------------------
function createLegend(container, items) {
  // Remove any stale legend from a previous connection
  const existing = container.querySelector(".tv-legend");
  if (existing) existing.remove();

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
    text.style.color = AXIS_COLOR;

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
// uPlot base options shared by both TS charts
// ---------------------------------------------------------------------------
function baseUplotOpts(container) {
  return {
    width: container.clientWidth,
    height: container.clientHeight,
    padding: [8, 12, 0, 0],
    legend: { show: false },
    cursor: {
      // Drag handling is taken over by our pan-zoom plugin
      drag: { x: false, y: false },
      points: { size: 7, width: 2 },
      focus: { prox: 30 },
    },
    scales: {
      x: { time: true },
    },
    axes: [
      {
        stroke: AXIS_COLOR,
        grid: { stroke: GRID_COLOR, width: 1 },
        ticks: { stroke: GRID_COLOR, width: 1, size: 4 },
        font: "11px 'Inter', sans-serif",
        values: (self, ticks) =>
          ticks.map(t => new Date(t * 1000).toLocaleTimeString("en-GB", { hour12: false, hour: "2-digit", minute: "2-digit" })),
      },
      {
        stroke: AXIS_COLOR,
        grid: { stroke: GRID_COLOR, width: 1 },
        ticks: { stroke: GRID_COLOR, width: 1, size: 4 },
        font: "11px 'Inter', sans-serif",
        size: 48,
        values: (self, ticks) => ticks.map(v => {
          // Compact numeric formatting: 1.2k, 34k, 1.5M — keeps y-axis narrow
          const abs = Math.abs(v);
          if (abs >= 1_000_000) return (v / 1_000_000).toFixed(1).replace(/\.0$/, "") + "M";
          if (abs >= 1_000) return (v / 1_000).toFixed(1).replace(/\.0$/, "") + "k";
          return v.toFixed(0);
        }),
      },
    ],
  };
}

// ---------------------------------------------------------------------------
// PnL Curve chart (uPlot)
// ---------------------------------------------------------------------------
function initPnlChart(pnlHistory, realizedHistory) {
  const container = document.getElementById("chart-pnl");
  container.innerHTML = "";

  const [xsP, ysP] = toColumns(pnlHistory);
  const [xsR, ysR] = toColumns(realizedHistory);

  // Align both series to the union of timestamps.
  // Since they come from the same sampler at the same cadence, xsP ≈ xsR.
  pnlData = [xsP, ysP, ysR.length === ysP.length ? ysR : ysP.map(() => 0)];

  const parentContainer = container.closest(".chart-container");
  const [totalEl, realEl] = createLegend(parentContainer, [
    { label: "Total PnL", color: BRAND },
    { label: "Realized", color: GREEN },
  ]);

  pnlPanZoom = createPanZoomController();

  // Update legend from either the crosshair index or (when idle) the latest point.
  const updateLegend = (u) => {
    const lastIdx = u.data[0].length - 1;
    if (lastIdx < 0) return;
    const idx = u.cursor.idx != null ? u.cursor.idx : lastIdx;
    const v1 = u.data[1][idx];
    const v2 = u.data[2][idx];
    totalEl.textContent = v1 != null ? formatCurrency(v1) : "--";
    realEl.textContent = v2 != null ? formatCurrency(v2) : "--";
  };

  const opts = {
    ...baseUplotOpts(container),
    plugins: [pnlPanZoom.plugin],
    series: [
      {},
      {
        label: "Total PnL",
        stroke: BRAND,
        width: 2,
        fill: "rgba(46, 163, 242, 0.18)",
        points: { show: false },
        value: (self, v) => (v == null ? "--" : formatCurrency(v)),
      },
      {
        label: "Realized",
        stroke: GREEN,
        width: 1.5,
        dash: [4, 4],
        points: { show: false },
        value: (self, v) => (v == null ? "--" : formatCurrency(v)),
      },
    ],
    scales: {
      x: { time: true },
      y: { range: paddedYRange(100, 0.1) },  // min span 100, 10% padding
    },
    hooks: {
      setCursor: [updateLegend],
      setData: [updateLegend],
    },
  };

  pnlChart = new uPlot(opts, pnlData, container);
}

// ---------------------------------------------------------------------------
// Spread Revenue chart (uPlot)
//
// Fix for "early spike": skip the leading run of zero-revenue points so the
// chart starts at the first non-zero value. Cumulative revenue only grows
// monotonically, so there's no information lost — we just don't force the
// chart to draw a near-vertical line from 0 to the current value.
// ---------------------------------------------------------------------------
function trimLeadingZeros(pairs) {
  let i = 0;
  while (i < pairs.length - 1 && pairs[i][1] === 0) i++;
  return pairs.slice(Math.max(0, i - 1));  // keep one zero point for context
}

function initSpreadChart(spreadHistory) {
  const container = document.getElementById("chart-spread");
  container.innerHTML = "";

  const [xs, ys] = toColumns(trimLeadingZeros(spreadHistory));
  spreadData = [xs, ys];

  const parentContainer = container.closest(".chart-container");
  const [revenueEl] = createLegend(parentContainer, [
    { label: "Revenue", color: ACCENT },
  ]);

  spreadPanZoom = createPanZoomController();

  const updateLegend = (u) => {
    const lastIdx = u.data[0].length - 1;
    if (lastIdx < 0) return;
    const idx = u.cursor.idx != null ? u.cursor.idx : lastIdx;
    const v = u.data[1][idx];
    revenueEl.textContent = v != null ? formatCurrency(v) : "--";
  };

  const opts = {
    ...baseUplotOpts(container),
    plugins: [spreadPanZoom.plugin],
    series: [
      {},
      {
        label: "Revenue",
        stroke: ACCENT,
        width: 2,
        fill: "rgba(14, 165, 233, 0.18)",
        points: { show: false },
        value: (self, v) => (v == null ? "--" : formatCurrency(v)),
      },
    ],
    scales: {
      x: { time: true },
      // Anchor bottom at (min - 5%) rather than 0, so the fill area doesn't
      // dominate when revenue grows into the thousands. Keeps the line visible.
      y: {
        range: (self, dataMin, dataMax) => {
          if (dataMin == null || dataMax == null) return [0, 1];
          const span = Math.max(dataMax - dataMin, 50);
          return [dataMin - span * 0.15, dataMax + span * 0.1];
        },
      },
    },
    hooks: {
      setCursor: [updateLegend],
      setData: [updateLegend],
    },
  };

  spreadChart = new uPlot(opts, spreadData, container);
}

// ---------------------------------------------------------------------------
// Incremental updates — append one point and re-render
// ---------------------------------------------------------------------------
const MAX_POINTS = 2000;

function pushPoint(data, t, ...values) {
  const xs = data[0];
  if (xs.length && xs[xs.length - 1] === t) {
    // Same second: overwrite last value instead of appending
    for (let i = 0; i < values.length; i++) {
      data[i + 1][data[i + 1].length - 1] = values[i];
    }
  } else {
    xs.push(t);
    for (let i = 0; i < values.length; i++) {
      data[i + 1].push(values[i]);
    }
  }
  // Evict oldest points when over cap
  while (xs.length > MAX_POINTS) {
    xs.shift();
    for (let i = 0; i < values.length; i++) {
      data[i + 1].shift();
    }
  }
}

function updatePnl(ts, totalPnl, realized) {
  if (!pnlChart) return;
  const t = Math.floor(ts);
  pushPoint(pnlData, t, totalPnl, realized);
  // When frozen (user panned/zoomed), preserve scales; otherwise auto-fit.
  pnlChart.setData(pnlData, !pnlPanZoom.state.frozen);
}

function updateSpread(ts, spreadVal) {
  if (!spreadChart) return;
  const t = Math.floor(ts);
  // Apply the same leading-zero suppression for live updates:
  // if the chart is empty and the first update is still 0, skip it.
  if (spreadData[0].length === 0 && spreadVal === 0) return;
  pushPoint(spreadData, t, spreadVal);
  spreadChart.setData(spreadData, !spreadPanZoom.state.frozen);
}

// ---------------------------------------------------------------------------
// Plotly: Client Yield (bar) and PnL Attribution (donut)
// ---------------------------------------------------------------------------
function initBarChart(clientPnl) {
  const ids = Object.keys(clientPnl).sort();
  const vals = ids.map(c => clientPnl[c]);
  const colors = vals.map(v => v >= 0 ? GREEN : "#f43f5e");

  Plotly.newPlot("chart-client-yield", [
    { x: ids, y: vals, type: "bar", marker: { color: colors },
      hovertemplate: "%{x}<br>PnL: %{y:,.2f}<extra></extra>" },
  ], {
    ...PLOTLY_LAYOUT,
    yaxis: { ...PLOTLY_LAYOUT.yaxis, title: "PnL (our perspective)" },
  }, PLOTLY_CONFIG);
}

// Fix for "donut labels cramped":
// Use `textinfo: "label"` only — no percent overlay. Percent appears in hover.
// Also use `textposition: "outside"` so labels never collide with the donut.
function initPieChart(instrumentPnl) {
  const instruments = Object.keys(instrumentPnl).sort();
  const vals = instruments.map(s => Math.abs(instrumentPnl[s]));

  Plotly.newPlot("chart-instrument-pnl", [
    {
      labels: instruments,
      values: vals,
      type: "pie",
      hole: 0.5,
      textinfo: "label",
      textposition: "outside",
      automargin: true,
      textfont: { size: 11, family: "'Inter', sans-serif", color: "#f0f4f8" },
      hovertemplate: "%{label}<br>Abs PnL: %{value:,.2f}<br>Share: %{percent}<extra></extra>",
      marker: {
        colors: ["#2ea3f2", "#10b981", "#f59e0b", "#f43f5e", "#0ea5e9", "#06b6d4"],
        line: { color: "rgba(6,10,16,0.8)", width: 2 },
      },
      sort: false,
    },
  ], {
    ...PLOTLY_LAYOUT,
    margin: { l: 30, r: 30, t: 20, b: 20 },
  }, PLOTLY_CONFIG);
}

function updateBarChart(clientPnl) {
  const ids = Object.keys(clientPnl).sort();
  const vals = ids.map(c => clientPnl[c]);
  const colors = vals.map(v => v >= 0 ? GREEN : "#f43f5e");
  Plotly.restyle("chart-client-yield", {
    x: [ids], y: [vals], "marker.color": [colors],
  }, [0]);
}

function updatePieChart(instrumentPnl) {
  const instruments = Object.keys(instrumentPnl).sort();
  const vals = instruments.map(s => Math.abs(instrumentPnl[s]));
  Plotly.restyle("chart-instrument-pnl", {
    labels: [instruments], values: [vals],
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
        lastMid: currentMid,
      };
      tile = quoteTiles[sym];
    }

    if (tile.lastMid !== undefined) {
      const diff = currentMid - tile.lastMid;
      if (Math.abs(diff) > 0.000001) {
        tile.el.classList.remove("flash-up", "flash-down");
        void tile.el.offsetWidth;  // trigger reflow
        tile.el.classList.add(diff > 0 ? "flash-up" : "flash-down");
      }
    }
    tile.lastMid = currentMid;
    tile.bidEl.textContent = q.bid.toFixed(decimals);
    tile.askEl.textContent = q.ask.toFixed(decimals);
  }
}

// ---------------------------------------------------------------------------
// DOM: Trade feed (prepend new trades only)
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
    "<span>" + formatTime(t.ts) + "</span>" +
    "<span>" + t.client + "</span>" +
    "<span>" + t.symbol + "</span>" +
    '<span class="' + cls + '">' + t.side + "</span>" +
    "<span>" + t.qty.toLocaleString() + "</span>" +
    "<span>" + t.price.toFixed(5) + "</span>";

  if (prepend) {
    feed.insertBefore(div, feed.firstChild);
    setTimeout(() => { div.classList.remove("new-trade"); }, 1000);
  } else {
    feed.appendChild(div);
  }
}

// ---------------------------------------------------------------------------
// Resize handling — uPlot doesn't auto-resize, so we observe containers
// ---------------------------------------------------------------------------
function setupResizeObserver() {
  const observer = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const id = entry.target.id;
      const { width, height } = entry.contentRect;
      if (id === "chart-pnl" && pnlChart) {
        pnlChart.setSize({ width, height });
      } else if (id === "chart-spread" && spreadChart) {
        spreadChart.setSize({ width, height });
      }
    }
  });
  observer.observe(document.getElementById("chart-pnl"));
  observer.observe(document.getElementById("chart-spread"));
}

// ---------------------------------------------------------------------------
// Message handlers
// ---------------------------------------------------------------------------
function handleSnapshot(data) {
  initPnlChart(data.pnl_history, data.realized_history);
  initSpreadChart(data.spread_history);
  initBarChart(data.client_pnl);
  initPieChart(data.instrument_pnl);
  updatePositionTable(data.positions);
  updateQuotes(data.quotes);
  initTradeFeed(data.recent_trades);
}

function handleDelta(data) {
  updatePnl(data.ts, data.total_pnl, data.total_realized);
  updateSpread(data.ts, data.total_spread_revenue);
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
  if (pnlChart) { pnlChart.destroy(); pnlChart = null; }
  if (spreadChart) { spreadChart.destroy(); spreadChart = null; }
  pnlPanZoom = null;
  spreadPanZoom = null;
  pnlData = [[], [], []];
  spreadData = [[], []];
  Object.keys(positionRows).forEach(k => delete positionRows[k]);
  Object.keys(quoteTiles).forEach(k => delete quoteTiles[k]);
  document.querySelector("#position-table tbody").innerHTML = "";
  document.getElementById("quotes-row").innerHTML = "";
  document.querySelectorAll(".tv-legend").forEach(el => el.remove());
  tradeFeedItems = [];
}

function connect() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(proto + "//" + location.host + "/ws");
  const statusEl = document.getElementById("status");

  ws.onopen = () => {
    statusEl.textContent = "Connected";
    statusEl.className = "status connected";
  };

  ws.onclose = () => {
    statusEl.textContent = "Reconnecting...";
    statusEl.className = "status disconnected";
    cleanupState();
    setTimeout(connect, 2000);
  };

  ws.onerror = () => ws.close();

  ws.onmessage = (event) => {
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
setupResizeObserver();
connect();
