# Architecture

## 1. Overview

The system simulates a market-making operation where Finalto quotes bid/ask
prices to clients, clients trade against those prices, and the resulting
exposure accumulates on our book. The dashboard visualises the book state in
real time.

Three independent concerns -- price generation, trade simulation, and risk
calculation -- are wired together with synchronous callbacks inside a single
asyncio event loop. The browser connects over WebSocket and receives
server-pushed updates at a fixed cadence.

---

## 2. System Context

```mermaid
C4Context
    title System Context

    Person(riskDesk, "Risk Desk", "Monitors book exposure,<br/>PnL, and client activity")

    System(dashboard, "Finalto Risk Dashboard", "Real-time MVP risk<br/>management dashboard")

    System_Ext(market, "Simulated Market", "GBM random-walk<br/>price generation")
    System_Ext(clients, "Simulated Clients", "Mock trading activity<br/>against quoted prices")

    Rel(riskDesk, dashboard, "Views in browser", "HTTP + WebSocket")
    Rel(market, dashboard, "Price quotes", "In-process callback")
    Rel(clients, dashboard, "Trade executions", "In-process callback")
```

---

## 3. High-Level Data Flow

```mermaid
graph LR
    subgraph Server ["Python process (asyncio)"]
        MD["MarketDataStreamer<br/>10 Hz tick loop"]
        TS["TradingSimulator"]
        BK["Book<br/>(positions, PnL)"]
        HX["History Sampler<br/>4 Hz"]
        WS["WebSocket handler<br/>4 Hz push"]

        MD -- "Quote callback" --> TS
        MD -- "Quote callback" --> BK
        TS -- "Trade callback" --> BK
        HX -- "record_history_point()" --> BK
        WS -- "snapshot() / delta()" --> BK
    end

    Browser["Browser<br/>Plotly.js + lightweight-charts"]
    WS -- "JSON over WS" --> Browser
```

---

## 4. Module Dependency Graph

```mermaid
graph TD
    config["config.py<br/><i>All tunables</i>"]

    subgraph market_data ["market_data/"]
        instruments["instruments.py<br/><i>Quote dataclass</i>"]
        price_gen["price_generator.py<br/><i>GBM engine</i>"]
        streamer["streamer.py<br/><i>Async tick loop</i>"]
    end

    subgraph trading ["trading/"]
        trade["trade.py<br/><i>Trade dataclass</i>"]
        simulator["simulator.py<br/><i>Mock clients</i>"]
    end

    subgraph risk ["risk/"]
        book["book.py<br/><i>Positions, PnL</i>"]
        engine["engine.py<br/><i>Wiring</i>"]
    end

    subgraph dashboard ["dashboard/"]
        routes["routes.py<br/><i>HTTP + WS</i>"]
        static["static/<br/><i>HTML, JS, CSS</i>"]
    end

    main["main.py<br/><i>FastAPI app</i>"]

    config --> price_gen
    config --> streamer
    config --> simulator
    config --> book
    config --> routes
    config --> engine

    instruments --> price_gen
    instruments --> streamer
    instruments --> book

    price_gen --> streamer
    trade --> simulator
    trade --> book

    streamer --> engine
    simulator --> engine
    book --> engine
    book --> routes

    engine --> main
    routes --> main
```

Arrows indicate import dependencies. No cycles exist. The `config` module is
the single source of truth for all tunables.

---

## 5. Domain Model

```mermaid
classDiagram
    class Quote {
        <<frozen dataclass>>
        +str symbol
        +float bid
        +float ask
        +float mid
        +float timestamp
        +spread() float
    }

    class Trade {
        <<frozen dataclass>>
        +int trade_id
        +str client_id
        +str symbol
        +Side side
        +int quantity
        +float price
        +float spread_captured
        +float timestamp
    }

    class Side {
        <<enum>>
        BUY
        SELL
    }

    class PositionEntry {
        <<dataclass>>
        +int net_quantity
        +float avg_entry_price
        +float realized_pnl
    }

    class Book {
        -Lock _lock
        -dict~str, PositionEntry~ _positions
        -dict~str, float~ _client_pnl
        -float _total_spread_revenue
        -deque _pnl_history
        -deque _realized_history
        -deque _spread_history
        +on_trade(Trade) void
        +on_quote(Quote) void
        +record_history_point() void
        +snapshot() dict
        +delta(int) dict
    }

    class PriceGenerator {
        -InstrumentConfig _config
        -Generator _rng
        -float _current_mid
        +next_quote(float dt) Quote
        +reset() void
    }

    class MarketDataStreamer {
        -dict~str, PriceGenerator~ _generators
        -list _subscribers
        +subscribe(Callable) void
        +run() coroutine
    }

    class TradingSimulator {
        -list~ClientConfig~ _clients
        -Generator _rng
        -list _subscribers
        +subscribe(Callable) void
        +on_quote(Quote) void
    }

    class RiskEngine {
        +Book book
        +MarketDataStreamer streamer
        +TradingSimulator simulator
        +run() coroutine
    }

    Trade --> Side
    Book --> PositionEntry
    Book --> Quote
    Book --> Trade
    MarketDataStreamer --> PriceGenerator
    MarketDataStreamer --> Quote
    TradingSimulator --> Trade
    RiskEngine --> Book
    RiskEngine --> MarketDataStreamer
    RiskEngine --> TradingSimulator
```

---

## 6. Sequence Diagrams

### 6a. Price Tick and Trade Execution

```mermaid
sequenceDiagram
    participant S as Streamer
    participant PG as PriceGenerator
    participant SIM as TradingSimulator
    participant BK as Book

    loop Every 100 ms
        S->>S: measure dt via monotonic clock
        S->>PG: next_quote(dt)
        PG-->>S: Quote(bid, ask, mid)
        S->>BK: on_quote(quote) [mark-to-market]
        S->>SIM: on_quote(quote)
        alt Client decides to trade
            SIM->>SIM: roll random, pick side/qty
            SIM->>BK: on_trade(trade)
            BK->>BK: update position, realize PnL
        end
    end
```

### 6b. WebSocket Lifecycle

```mermaid
sequenceDiagram
    participant B as Browser
    participant WS as WebSocket Handler
    participant BK as Book

    B->>WS: Connect /ws
    WS->>WS: accept()
    WS->>BK: snapshot()
    BK-->>WS: full payload + history
    WS->>B: JSON (type: "snapshot")

    loop Every 250 ms
        WS->>BK: delta(last_trade_id)
        BK-->>WS: lightweight payload
        WS->>B: JSON (type: "delta")
    end

    B--xWS: Disconnect
    WS->>WS: cleanup
```

### 6c. Frontend Chart Update

```mermaid
sequenceDiagram
    participant WS as WebSocket
    participant H as Message Handler
    participant TV as TradingView Charts
    participant PL as Plotly Charts
    participant DOM as DOM Elements

    WS->>H: onmessage(data)

    alt type == "snapshot"
        H->>TV: createChart() + setData()
        H->>PL: Plotly.newPlot()
        H->>DOM: create position rows, quote tiles
    else type == "delta"
        H->>TV: series.update(point)
        H->>PL: Plotly.restyle(data)
        H->>DOM: update textContent in-place
    end
```

---

## 7. Position Management State Machine

```mermaid
stateDiagram-v2
    [*] --> Flat: Initial state

    Flat --> Long: Client SELL (we buy)
    Flat --> Short: Client BUY (we sell)

    Long --> Long: Client SELL (add to long)
    Long --> Long: Client BUY < position (partial close)
    Long --> Flat: Client BUY == position (full close)
    Long --> Short: Client BUY > position (flip)

    Short --> Short: Client BUY (add to short)
    Short --> Short: Client SELL < |position| (partial close)
    Short --> Flat: Client SELL == |position| (full close)
    Short --> Long: Client SELL > |position| (flip)

    note right of Long
        Realized PnL calculated
        on partial/full close
        and flip transitions
    end note
```

---

## 8. Data Contract: WebSocket Messages

### Snapshot (sent once on connect)

```
{
  "type":                   "snapshot",
  "ts":                     float,          // epoch seconds
  "total_pnl":              float,
  "total_realized":         float,
  "total_unrealized":       float,
  "total_spread_revenue":   float,
  "trade_count":            int,
  "positions":              [ {symbol, net_qty, avg_entry, mid, unrealized, realized} ],
  "pnl_history":            [ [ts, value], ... ],    // up to 2000 points
  "realized_history":       [ [ts, value], ... ],
  "spread_history":         [ [ts, value], ... ],
  "client_pnl":             { client_id: float },
  "instrument_pnl":         { symbol: float },
  "spread_by_instrument":   { symbol: float },
  "trade_count_by_client":  { client_id: int },
  "trade_count_by_instrument": { symbol: int },
  "recent_trades":          [ {id, client, symbol, side, qty, price, ts} ],
  "quotes":                 { symbol: {bid, ask, mid} }
}
```

### Delta (sent every 250 ms after snapshot)

```
{
  "type":                   "delta",
  "ts":                     float,
  "total_pnl":              float,
  "total_realized":         float,
  "total_unrealized":       float,
  "total_spread_revenue":   float,
  "trade_count":            int,
  "positions":              [ ... ],       // same shape as snapshot
  "client_pnl":             { ... },
  "instrument_pnl":         { ... },
  "new_trades":             [ ... ],       // only trades since last_trade_id
  "quotes":                 { ... }
}
```

The delta omits `pnl_history`, `realized_history`, `spread_history`, and
`spread_by_instrument` to keep the payload under 2 KB.

---

## 9. Threading and Concurrency Model

```mermaid
graph TB
    subgraph EL ["asyncio event loop (single OS thread)"]
        T1["Task 1: streamer.run()<br/>sleep(0.1) -> tick generators<br/>-> sync callbacks"]
        T2["Task 2: _sample_history()<br/>sleep(0.25) -> record_history_point()"]
        T3["Task 3+: websocket_endpoint()<br/>sleep(0.25) -> snapshot/delta"]
    end

    LK["threading.Lock<br/>(uncontended, defence-in-depth)"]

    T1 -.->|"acquires"| LK
    T2 -.->|"acquires"| LK
    T3 -.->|"acquires"| LK

    style LK fill:#ff9100,color:#000
```

All tasks run cooperatively on one thread. The lock is never contended in the
current architecture but guards against future changes (e.g., moving
callbacks to a thread pool executor).

---

## 10. Security Boundaries

```mermaid
graph LR
    subgraph Trust ["Trusted (server process)"]
        Engine["RiskEngine"]
        Book["Book"]
        Streamer["Streamer"]
    end

    subgraph Boundary ["System boundary"]
        WS["WebSocket /ws<br/>(server-push only,<br/>no client input parsed)"]
        HTTP["GET /<br/>GET /static/*<br/>(StaticFiles mount,<br/>path traversal safe)"]
    end

    subgraph Untrusted ["Untrusted (browser)"]
        Browser["Dashboard UI"]
    end

    Engine --> Book
    Book --> WS
    HTTP --> Browser
    WS --> Browser

    style Boundary fill:#448aff22,stroke:#448aff
```

**Mitigations applied:**
- Static files served via FastAPI `StaticFiles` (no hand-rolled path resolution)
- WebSocket is server-push only; no client messages are read or parsed
- No user-supplied data enters the backend (all data is generated in-process)
- No secrets, API keys, or environment variables in the codebase
- No database; all state is in-memory and ephemeral

---

## 11. Scalability Design

| Dimension | Current | 10x | Mitigation |
|-----------|---------|-----|------------|
| Instruments | 6 | 60 | Tick loop is O(instruments); 60 generators at 10 Hz is ~2 ms. |
| Clients | 5 | 50 | ~3000 random rolls/tick. Sub-ms. |
| Trade rate | ~50/s | ~500/s | Book processes trades in O(1). Feed capped at 200. |
| WS viewers | 1 | 10 | Each viewer gets independent snapshot/delta at 4 Hz. <10 KB payload. |
| History depth | 2000 pts | 2000 pts | Bounded `deque`; auto-evicts oldest. |

**Key throttle:** Dashboard push rate (4 Hz) is decoupled from the price
tick rate (10 Hz). Scaling instruments or clients does NOT increase WebSocket
traffic or frontend rendering load.

**If 10x jams the dashboard:** Add server-side aggregation -- batch quotes
into 1-second OHLC bars instead of raw ticks. The pub/sub callback
architecture makes this a one-line wrapper.

---

## 12. Configuration Reference

All tunables live in `src/config.py`:

| Parameter | Default | Effect |
|-----------|---------|--------|
| `PRICE_TICK_INTERVAL_S` | 0.1 | Price update frequency (10 Hz) |
| `DASHBOARD_PUSH_INTERVAL_S` | 0.25 | Dashboard refresh rate (4 Hz) |
| `INSTRUMENTS` | 6 FX pairs | Add/remove to scale |
| `CLIENTS` | 5 clients | Add/remove; tune `trade_probability` |
| `MAX_TRADE_FEED_LENGTH` | 200 | Cap on recent trades in memory |
| `HISTORY_MAXLEN` | 2000 | Max chart data points (~500 s at 4 Hz) |
| `TRADING_DAYS_PER_YEAR` | 252 | GBM annualisation factor |
| `TRADING_HOURS_PER_DAY` | 8 | GBM annualisation factor |

---

## 13. Project Structure

```
src/
  config.py                    # all tunables in one place
  main.py                      # FastAPI app, lifespan, StaticFiles mount
  market_data/
    instruments.py             # Quote (frozen dataclass)
    price_generator.py         # GBM random walk per instrument
    streamer.py                # async tick loop, pub/sub callbacks
  trading/
    trade.py                   # Trade (frozen dataclass), Side enum
    simulator.py               # mock client trade generation
  risk/
    book.py                    # position tracking, PnL, spread revenue
    engine.py                  # wires streamer -> simulator -> book
  dashboard/
    routes.py                  # HTTP + WebSocket endpoints
    static/
      index.html               # single-page dashboard shell
      style.css                # dark theme, grid layout
      app.js                   # WS client, chart rendering
tests/
  conftest.py                  # shared fixtures
  test_price_generator.py      # GBM correctness, determinism, spread invariant
  test_book.py                 # position direction, PnL, flips, snapshots
  test_trade.py                # model immutability
  test_simulator.py            # trade generation, deduplication, determinism
docs/
  architecture.md              # this file
```

---

## 14. Design Decisions

| Decision | Rationale |
|----------|-----------|
| **Callbacks over asyncio queues** | Simpler, zero-dependency, sufficient for single-process. Callbacks can be swapped for Redis/Kafka without changing core logic. |
| **`threading.Lock` in single-threaded app** | Defence in depth. Uncontended acquire is ~50 ns. Prevents bugs if concurrency model changes. |
| **Snapshot + delta protocol** | Snapshot is ~20 KB (2000-point history). Sending that 4x/s wastes bandwidth and causes chart flicker. Deltas are <2 KB. |
| **TradingView lightweight-charts** | Purpose-built for streaming financial data. Native crosshair, auto-scroll, canvas rendering. Plotly.js kept for bar/pie only. |
| **`deque(maxlen=N)` for history** | O(1) auto-eviction, no conditional check, no memory allocation on trim. |
| **History sampling decoupled from viewers** | `record_history_point()` runs at 4 Hz regardless of WebSocket connections. No viewer bias in the time-series. |
| **`time.monotonic` for intervals** | Immune to NTP jumps and system clock adjustments. `time.time()` only used for display timestamps. |
| **FastAPI `StaticFiles` mount** | Built-in path traversal protection. No hand-rolled file serving. |
