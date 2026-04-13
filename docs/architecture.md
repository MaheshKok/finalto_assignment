# Architect Blueprint: Finalto Risk Dashboard

---

## 1. Problem Decomposition

The brief asks for three things glued together:

```
Price Generation  -->  Trade Simulation  -->  Risk Dashboard
  (streaming)            (consuming)           (visualising)
```

Each is an independent concern. The architecture must keep them decoupled so
they can be developed, tested, and scaled independently.

### Constraints from the brief

| Constraint | Implication |
|-----------|-------------|
| "clone, install, run" | Single repo, single process, `make run` or equivalent. No Docker, no external DB, no message broker. |
| "zero runtime errors" | No panics, no unhandled exceptions, no race conditions. Defensive coding at boundaries. |
| "real-time, no lag" | Sub-second end-to-end latency from price tick to dashboard pixel. |
| "10x scale" | Must not break with 60 instruments, 50 clients, 500 trades/s. Throttling strategy required. |
| "readability" | Python-native patterns. No frameworks the reviewer needs to learn. Minimal dependencies. |

---

## 2. Technology Choices

| Layer | Choice | Why |
|-------|--------|-----|
| Language | Python 3.12+ | Required by brief ("good Python knowledge") |
| Web framework | **FastAPI** | Async-native, WebSocket support built in, trivial to install, well-documented |
| ASGI server | **uvicorn** | Standard FastAPI companion, zero config |
| Real-time push | **WebSocket** | Native browser support, bidirectional, low overhead. SSE is an alternative but WebSocket is more natural for high-frequency push. |
| Price generation | **numpy** | Fast RNG for GBM. Single dependency, universally installed. |
| Time-series charts | **TradingView lightweight-charts** (CDN) | Purpose-built for streaming financial data. Crosshair, auto-scroll, pan/zoom out of the box. Far smoother than Plotly for real-time line charts. |
| Bar/pie charts | **Plotly.js** (CDN) | Hover interactivity, good dark-theme support. Only used where lightweight-charts has no equivalent. |
| Styling | Vanilla CSS (dark theme) | No build step, no npm, no Tailwind. Reviewer can read it. |
| Testing | **pytest** | Standard. No test runner to configure. |

**Rejected alternatives:**
- Dash/Streamlit: callback-based update model fights real-time streaming.
- Redis/Kafka: over-engineering for a single-process MVP.
- React/Vue: requires npm toolchain. Vanilla JS with CDN libs is simpler.
- SSE: one-way only, no back-channel for future interactive features.

---

## 3. High-Level Architecture

```mermaid
graph TB
    subgraph Process ["Single Python Process"]
        direction TB

        subgraph Generation ["Market Data Layer"]
            CFG["config.py<br/>instruments, clients, timing"]
            PG["PriceGenerator<br/>per instrument"]
            STR["MarketDataStreamer<br/>async tick loop"]
            CFG --> PG
            PG --> STR
        end

        subgraph Simulation ["Trading Layer"]
            SIM["TradingSimulator<br/>per client"]
        end

        subgraph Risk ["Risk Layer"]
            BK["Book<br/>positions, PnL, history"]
            ENG["RiskEngine<br/>wiring + history sampler"]
        end

        subgraph Serving ["Dashboard Layer"]
            API["FastAPI<br/>HTTP + WS routes"]
            STATIC["StaticFiles<br/>HTML, JS, CSS"]
        end

        STR -- "quote callback" --> SIM
        STR -- "quote callback" --> BK
        SIM -- "trade callback" --> BK
        ENG -- "owns" --> STR
        ENG -- "owns" --> SIM
        ENG -- "owns" --> BK
        BK -- "snapshot/delta" --> API
    end

    BROWSER["Browser<br/>lightweight-charts + Plotly.js"]
    API -- "WebSocket JSON" --> BROWSER
    STATIC -- "HTTP GET" --> BROWSER
```

### Why single-process?

The brief says "clone, install, run". A single process with asyncio is the
simplest deployment model. There is no state to persist (no DB), no
inter-process communication to manage, and the workload (6 instruments, 5
clients) fits comfortably in one thread.

---

## 4. Callback Pub/Sub Wiring

The components are connected with plain Python callables — no framework, no
event bus, no dependency injection. Each component exposes a `subscribe()`
method and calls registered callbacks synchronously.

```mermaid
sequenceDiagram
    participant S as MarketDataStreamer
    participant PG as PriceGenerator
    participant SIM as TradingSimulator
    participant BK as Book

    Note over S: Every 100 ms (10 Hz)
    S->>PG: next_quote(dt)
    PG-->>S: Quote
    S->>BK: on_quote(quote)
    S->>SIM: on_quote(quote)
    alt Client decides to trade
        SIM->>BK: on_trade(trade)
    end
```

**Why synchronous callbacks instead of queues?**
- Zero latency: the trade hits the book in the same tick as the quote.
- Zero complexity: no queue draining, no backpressure logic.
- Easy to test: call the callback, assert the state.
- Swappable later: the same `Callable` interface can wrap a Kafka producer
  if the system ever needs to distribute.

---

## 5. Data Models

All models are frozen dataclasses. The Book is the only mutable state.

```mermaid
erDiagram
    INSTRUMENT_CONFIG {
        string symbol PK
        float initial_mid
        float tick_size
        float half_spread
        float volatility
    }

    CLIENT_CONFIG {
        string client_id PK
        string name
        float trade_probability
        int max_quantity
    }

    QUOTE {
        string symbol FK
        float bid
        float ask
        float mid
        float timestamp
    }

    TRADE {
        int trade_id PK
        string client_id FK
        string symbol FK
        string side
        int quantity
        float price
        float spread_captured
        float timestamp
    }

    POSITION_ENTRY {
        string symbol FK
        int net_quantity
        float avg_entry_price
        float realized_pnl
    }

    INSTRUMENT_CONFIG ||--o{ QUOTE : generates
    CLIENT_CONFIG ||--o{ TRADE : executes
    QUOTE ||--o{ TRADE : "priced from"
    TRADE ||--o| POSITION_ENTRY : updates
```

---

## 6. Book: The Core State Machine

The Book is the most critical component. It must handle every trade correctly
across three state transitions.

```mermaid
stateDiagram-v2
    [*] --> Flat

    Flat --> Long: Client SELL (we buy)
    Flat --> Short: Client BUY (we sell)

    Long --> Long: Client SELL (add)
    Long --> Long: Client BUY < qty (partial close, realize PnL)
    Long --> Flat: Client BUY == qty (full close, realize PnL)
    Long --> Short: Client BUY > qty (flip, realize PnL on closed portion)

    Short --> Short: Client BUY (add)
    Short --> Short: Client SELL < |qty| (partial close, realize PnL)
    Short --> Flat: Client SELL == |qty| (full close, realize PnL)
    Short --> Long: Client SELL > |qty| (flip, realize PnL on closed portion)
```

### PnL Calculation

```
Unrealized PnL = direction * (current_mid - avg_entry) * |net_quantity|
  where direction = +1 if long, -1 if short

Realized PnL = accumulated from closed positions
  on close: direction * (exit_price - avg_entry) * close_quantity

Total PnL = Realized + Unrealized

Spread Revenue = sum of (half_spread * quantity) across all trades
```

### Thread Safety

The Book holds a `threading.Lock`. Every public method acquires it. In a
single-threaded asyncio app this is uncontended (cooperative scheduling means
tasks don't preempt), but the lock exists as defence-in-depth against future
changes.

---

## 7. Dashboard: Snapshot + Delta Protocol

Sending the full book state (including 2000-point history arrays) on every
push cycle is wasteful and causes chart flicker. Instead:

```mermaid
sequenceDiagram
    participant B as Browser
    participant WS as WebSocket Handler
    participant BK as Book

    B->>WS: Connect
    WS->>BK: snapshot()
    Note right of BK: Full payload (~20 KB)<br/>includes all history arrays
    BK-->>WS: {type: "snapshot", pnl_history: [...], ...}
    WS->>B: JSON

    loop Every 250 ms
        WS->>BK: delta(last_trade_id)
        Note right of BK: Lightweight (~2 KB)<br/>only latest values + new trades
        BK-->>WS: {type: "delta", total_pnl: ..., new_trades: [...]}
        WS->>B: JSON
    end
```

**Frontend handling:**
- On `snapshot`: create charts with full history (`setData`, `Plotly.newPlot`)
- On `delta`: append one point (`series.update`, `Plotly.restyle`), update
  DOM nodes in-place (no innerHTML teardown)

This eliminates flicker and keeps bandwidth low.

---

## 8. History Sampling

History must accumulate independently of whether anyone is viewing the
dashboard. If history were only appended inside `snapshot()`/`delta()`, a
dashboard that connects after 5 minutes would see zero history.

**Solution:** A separate asyncio task (`_sample_history`) runs at the
dashboard push rate (4 Hz) and calls `Book.record_history_point()`. This
populates the deques regardless of WebSocket connections.

```mermaid
graph LR
    subgraph "asyncio tasks"
        T1["streamer.run()<br/>10 Hz"]
        T2["_sample_history()<br/>4 Hz"]
        T3["websocket_endpoint()<br/>4 Hz per viewer"]
    end

    BK["Book"]

    T1 -->|"on_quote, on_trade<br/>(via callbacks)"| BK
    T2 -->|"record_history_point()"| BK
    T3 -->|"snapshot() / delta()"| BK
```

History is stored in `deque(maxlen=2000)` — auto-evicts the oldest point
when full. No manual trim logic needed.

---

## 9. Frontend Chart Strategy

| Chart | Library | Update Method | Why |
|-------|---------|---------------|-----|
| PnL Curve | lightweight-charts | `series.update()` | Crosshair, auto-scroll, pan/zoom. Financial-grade UX. |
| Spread Revenue | lightweight-charts | `series.update()` | Same benefits. Area series with gradient fill. |
| Client Yield | Plotly.js (bar) | `Plotly.restyle()` | Bar chart with dynamic colour (green/red). |
| PnL Attribution | Plotly.js (donut) | `Plotly.restyle()` | Pie/donut with hover tooltips. |
| Position Table | Vanilla DOM | `textContent` update | 6 rows, updated in-place. No library needed. |
| Trade Feed | Vanilla DOM | `insertBefore` | Prepend new trades, trim old ones. |
| Live Quotes | Vanilla DOM | `textContent` update | 6 tiles, updated in-place. |

**Key constraint:** Never use `innerHTML` for updates. It causes full DOM
teardown/rebuild, which at 4 Hz produces visible flicker. Always update
existing DOM nodes in-place.

---

## 10. Scalability Strategy

The critical insight: **decouple the tick rate from the push rate**.

```
Price ticks:     10 Hz  (configurable)
History sample:   4 Hz  (configurable)
Dashboard push:   4 Hz  (configurable)
```

Scaling instruments or clients increases CPU work in the tick loop but does
NOT increase WebSocket traffic. The dashboard always pushes at 4 Hz
regardless of how many prices or trades are generated per second.

| Dimension | Current | 10x | Risk | Mitigation |
|-----------|---------|-----|------|------------|
| Instruments | 6 | 60 | Tick loop wall time | O(N), ~2 ms at 60. Fine. |
| Clients | 5 | 50 | Random rolls per tick | ~3000/tick. Sub-ms. Fine. |
| Trades/s | ~50 | ~500 | Book lock time | O(1) per trade. Fine. |
| WS viewers | 1 | 10 | Snapshot serialization | Each gets independent delta. <10 KB. Fine. |
| History | 2000 pts | 2000 pts | Memory | Bounded deque. ~48 KB. Fine. |

**If 10x still jams:** Aggregate prices into 1s OHLC bars server-side. The
callback architecture makes this a one-line wrapper around `on_quote`.

---

## 11. Project Structure

```
finalto-assignment/
  Makefile                     # install, run, test, lint, clean
  requirements.txt             # pinned versions, minimal deps
  pyproject.toml               # pytest config
  README.md                    # clone -> install -> run in 3 commands
  assignment.md                # original brief
  docs/
    architecture.md            # post-implementation architecture (the built system)
    architect_claude.md        # this file (pre-implementation design)
  src/
    __init__.py
    config.py                  # ALL tunables: instruments, clients, timing, server
    main.py                    # FastAPI app, lifespan, StaticFiles mount
    market_data/
      __init__.py
      instruments.py           # Quote frozen dataclass
      price_generator.py       # GBM per instrument (seeded for determinism)
      streamer.py              # async tick loop, subscribe/callback pattern
    trading/
      __init__.py
      trade.py                 # Trade frozen dataclass, Side enum
      simulator.py             # per-client random trading against quotes
    risk/
      __init__.py
      book.py                  # positions, PnL, spread, history (the core)
      engine.py                # wires streamer -> simulator -> book
    dashboard/
      __init__.py
      routes.py                # GET / + WS /ws
      static/
        index.html             # single-page shell
        style.css              # dark theme, CSS grid
        app.js                 # WS client, chart rendering
  tests/
    __init__.py
    conftest.py                # shared fixtures
    test_price_generator.py    # GBM correctness, spread invariant
    test_book.py               # position transitions, PnL, flips
    test_trade.py              # model immutability
    test_simulator.py          # trade generation, determinism
```

## 12. Dependency Graph (no cycles)

```mermaid
graph TD
    config --> market_data.instruments
    config --> market_data.price_generator
    config --> market_data.streamer
    config --> trading.simulator
    config --> risk.book
    config --> risk.engine
    config --> dashboard.routes

    market_data.instruments --> market_data.price_generator
    market_data.instruments --> market_data.streamer
    market_data.instruments --> risk.book

    market_data.price_generator --> market_data.streamer

    trading.trade --> trading.simulator
    trading.trade --> risk.book

    market_data.streamer --> risk.engine
    trading.simulator --> risk.engine
    risk.book --> risk.engine
    risk.book --> dashboard.routes

    risk.engine --> main
    dashboard.routes --> main
```

The dependency graph is a DAG (no cycles). Every module imports downward.
`config` is the root. `main` is the leaf.

---

## 13. Security Considerations

| Risk | Mitigation |
|------|-----------|
| Path traversal on static files | Use FastAPI `StaticFiles` mount, never hand-roll file serving |
| WebSocket injection | Server-push only; never read or parse client messages |
| Secrets in source | No secrets exist (no DB, no API keys, no auth). All data is generated in-process. |
| CDN compromise (Plotly, LW-charts) | Low risk for internal MVP. Add SRI hashes before broader deployment. |
| Denial of service | Internal tool. Rate-limit WebSocket connections if exposed externally. |

---

## 14. Evaluation Criteria Traceability

| Criterion | How the architecture addresses it |
|-----------|----------------------------------|
| **Reproducibility** | Single `make install && make run`. No Docker, no DB, no env vars. requirements.txt pins all versions. |
| **Stability** | Frozen dataclasses prevent mutation bugs. Lock protects shared state. Deques prevent unbounded memory. WebSocket auto-reconnects on disconnect. |
| **Performance** | Sub-100ms tick-to-pixel latency. Snapshot+delta protocol avoids redundant data. In-place DOM updates avoid flicker. lightweight-charts canvas rendering. |
| **Scalability** | Tick rate decoupled from push rate. O(1) book operations. Bounded history. 10x table shows headroom. |
| **Readability** | ~1100 lines of Python. No metaprogramming, no decorators beyond `@dataclass`, no magic. Every file has a docstring. Config in one place. |


---

## 15. Design Decisions

| Decision | Rationale |
|----------|-----------|
| **Callbacks over asyncio queues** | Simpler, zero-dependency, sufficient for single-process. Callbacks can be swapped for Redis/Kafka without changing core logic. |
| **`threading.Lock` in single-threaded app** | Defence in depth. Uncontended acquire is ~50 ns. Prevents bugs if concurrency model changes. |
| **Snapshot + delta protocol** | Snapshot contains full history arrays; deltas send only current aggregates and newly seen trades. This keeps steady-state payloads small and avoids rehydrating charts on every push. |
| **uPlot for time-series charts** | Lightweight canvas charting with explicit control over pan/zoom and incremental updates. Plotly.js is kept for bar and donut charts only. |
| **`deque(maxlen=N)` for history** | O(1) auto-eviction, no conditional check, no memory allocation on trim. |
| **History sampling decoupled from viewers** | `record_history_point()` runs at the dashboard cadence regardless of WebSocket connections. No viewer bias in the time-series. |
| **`time.monotonic` for intervals** | Immune to NTP jumps and system clock adjustments. `time.time()` only used for display timestamps. |
| **FastAPI `StaticFiles` mount** | Built-in path traversal protection. No hand-rolled file serving. |
