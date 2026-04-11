# Finalto Risk Dashboard Architecture

## Purpose

Build a reproducible MVP risk management dashboard that simulates live market
prices, mock client trading, and real-time book metrics:

- PnL curve: realized plus unrealized PnL over time
- Monetization: cumulative bid-ask spread capture
- Client yield: per-client contribution and flow quality
- PnL attribution: PnL by instrument
- Position summary: current exposure and mark-to-market value
- Trade feed: recent executed trades

The design should prioritize correctness, stability, and clarity over
production infrastructure. The best architecture for this assignment is a
single-process async application with explicit domain boundaries and bounded
in-memory state.

## Design Principles

- Keep the MVP runnable with `make install`, `make run`, and `make test`.
- Keep domain logic independent from FastAPI and browser code.
- Use deterministic seeds by default so reviewers can reproduce behavior.
- Treat quotes, trades, positions, and metric snapshots as typed domain models.
- Use bounded queues and bounded history buffers so 10x scale does not create
  unbounded memory growth.
- Decouple internal tick rate from dashboard push rate.
- Make reads side-effect free: dashboards should observe state, not mutate it.
- Prefer small modules with clear ownership over framework-heavy abstractions.

## Recommended Architecture

```mermaid
flowchart LR
    Config["Config"]
    PriceGen["Price Generators"]
    QuoteBus["Quote Queue"]
    Sim["Trading Simulator"]
    TradeBus["Trade Queue"]
    Book["Book Engine"]
    Metrics["Metrics Sampler"]
    WS["WebSocket Publisher"]
    UI["Browser Dashboard"]

    Config --> PriceGen
    Config --> Sim
    PriceGen --> QuoteBus
    QuoteBus --> Sim
    QuoteBus --> Book
    Sim --> TradeBus
    TradeBus --> Book
    Book --> Metrics
    Metrics --> WS
    WS --> UI
```

Use one FastAPI application process with `asyncio` tasks:

- Market data task produces quotes at the configured tick interval.
- Trading simulator consumes quotes and emits trades.
- Book engine consumes quotes and trades and updates positions.
- Metrics sampler records dashboard history at a fixed cadence.
- WebSocket endpoint pushes snapshots/deltas at a throttled cadence.

This is enough for the assignment and avoids a message broker, database, or
background worker system that would add setup cost without improving the MVP.

## Module Layout

```text
src/
  config.py
  main.py
  domain/
    models.py
    enums.py
  market_data/
    price_generator.py
    streamer.py
  trading/
    simulator.py
  risk/
    book.py
    metrics.py
    attribution.py
  dashboard/
    routes.py
    static/
      index.html
      style.css
      app.js
tests/
  test_price_generator.py
  test_simulator.py
  test_book.py
  test_metrics.py
  test_websocket_payloads.py
```

### `config.py`

Owns all tunable values:

- instruments, initial mids, spreads, volatility
- clients, trade probabilities, max quantity
- tick interval, dashboard interval, history size, trade feed size
- RNG seed values
- host and port, with environment overrides

Keep config as plain dataclasses and constants. Do not hide assignment settings
inside implementation code.

### `domain/models.py`

Defines immutable models:

- `Quote(symbol, bid, ask, mid, timestamp)`
- `Trade(id, client_id, symbol, side, quantity, price, spread_captured, timestamp)`
- `Position(symbol, net_quantity, avg_entry_price, realized_pnl)`
- `MetricSnapshot(...)`

These models should not import FastAPI, Plotly, or simulator code.

### `market_data/price_generator.py`

Generates geometric Brownian motion mid-prices:

```text
S(t + dt) = S(t) * exp((-0.5 * sigma^2) * dt + sigma * sqrt(dt) * Z)
```

The generator then applies a fixed half-spread to produce bid and ask.

Key decisions:

- Use `time.monotonic()` for elapsed time.
- Use epoch seconds only for event timestamps sent to the dashboard.
- Keep RNG injectable for deterministic tests.
- Keep tick size available even if the MVP does not round prices initially.

### `market_data/streamer.py`

Owns the async quote production loop. It should publish quotes into an
`asyncio.Queue[Quote]` with a bounded max size.

If consumers fall behind, prefer dropping stale quotes per instrument over
letting memory grow. The dashboard needs current state more than every
intermediate quote.

### `trading/simulator.py`

Consumes quotes and emits mock trades.

Simulation rules:

- For each quote, each client has a probability of trading.
- Client BUY fills at our ask, so the book becomes shorter.
- Client SELL fills at our bid, so the book becomes longer.
- Quantity is randomized within client limits, preferably in realistic lots.
- Spread captured is `half_spread * quantity`.

Keep simulator behavior deterministic when seeded.

### `risk/book.py`

Owns mutable risk state:

- current positions by instrument
- latest quote by instrument
- realized PnL by instrument
- spread revenue by instrument and client
- recent trade feed
- current trade counts

Position direction must be from our perspective:

- client buys means we sell, so `net_quantity` decreases
- client sells means we buy, so `net_quantity` increases

The book should expose read-only snapshot methods. Snapshot methods must not
append history, increment counters, or otherwise mutate state.

### `risk/attribution.py`

Keep attribution logic separate from position bookkeeping once it grows beyond
simple arithmetic.

Recommended client yield definition for the MVP:

- `client_yield = client_spread_revenue + client_realized_pnl`

This makes every trade contribute spread revenue immediately. Realized PnL is
assigned to the client whose trade closed or flipped inventory. If time allows,
add an explicit flow-quality metric:

- `client_markout_pnl_5s`: PnL from the client fill price to the mid-price
  five seconds later, signed from our perspective.

That markout metric is a better proxy for toxic flow than realized inventory
PnL alone.

### `risk/metrics.py`

Owns sampled dashboard state:

- PnL history
- realized history
- spread revenue history
- latest computed dashboard payload

The sampler should run at the dashboard cadence, for example 4 Hz. It records
one point per cadence no matter how many browser clients are connected.

Use `collections.deque(maxlen=N)` for all histories.

### `dashboard/routes.py`

Owns HTTP and WebSocket routes only:

- `GET /` serves the static dashboard.
- `GET /static/*` serves assets through `StaticFiles`.
- `GET /health` returns a small health payload.
- `WS /ws` sends one full snapshot, then throttled deltas.

WebSocket handlers should not compute or mutate risk state. They should read
already prepared snapshots or call read-only serialization methods.

### `dashboard/static/*`

The browser should do presentation work only:

- connect to `/ws`
- render KPIs
- update charts incrementally
- update tables and trade feed in place
- reconnect on disconnect

Keep chart points bounded client-side too. The server should avoid flooding the
browser by sending deltas at a fixed cadence.

## Data Flow

1. Market data streamer ticks every configured interval.
2. For each instrument, it creates a quote and publishes it.
3. Book receives the quote and updates mark-to-market reference prices.
4. Trading simulator receives the quote and may emit trades.
5. Book receives trades and updates positions, realized PnL, spread revenue,
   attribution, trade counts, and recent trade feed.
6. Metrics sampler records a history point at dashboard cadence.
7. WebSocket endpoint sends the latest snapshot or delta to each browser.
8. Browser updates charts and tables without forcing full redraws where possible.

## PnL Calculation

For each instrument:

```text
unrealized_pnl = sign(net_quantity) * (current_mid - avg_entry_price) * abs(net_quantity)
instrument_pnl = realized_pnl + unrealized_pnl
total_pnl = sum(instrument_pnl)
```

When a trade is on the same side as the existing position:

- update weighted average entry price
- do not realize PnL

When a trade reduces the existing position:

- realize PnL on the closed quantity
- keep average entry unchanged on the remaining open quantity

When a trade flips the position:

- realize PnL on the closed quantity
- open the excess quantity at the new trade price

## WebSocket Payloads

Initial snapshot:

```json
{
  "type": "snapshot",
  "ts": 1710000000.0,
  "total_pnl": 1234.56,
  "total_realized": 1000.0,
  "total_unrealized": 234.56,
  "total_spread_revenue": 500.0,
  "positions": [],
  "pnl_history": [],
  "realized_history": [],
  "spread_history": [],
  "client_pnl": {},
  "instrument_pnl": {},
  "recent_trades": [],
  "quotes": {}
}
```

Delta:

```json
{
  "type": "delta",
  "ts": 1710000001.0,
  "total_pnl": 1250.0,
  "total_realized": 1000.0,
  "total_unrealized": 250.0,
  "total_spread_revenue": 520.0,
  "positions": [],
  "client_pnl": {},
  "instrument_pnl": {},
  "new_trades": [],
  "quotes": {}
}
```

Keep payload keys stable. The frontend should tolerate missing optional fields,
but the backend should test the contract.

## Concurrency Model

Use `asyncio` tasks and queues:

- `quote_queue`: bounded queue for quotes
- `trade_queue`: bounded queue for trades
- one writer owns book mutation to avoid races
- many WebSocket readers observe read-only snapshots

If a simple callback-based design is chosen for the first pass, keep all
callbacks synchronous and in one event loop. Do not combine callbacks with
threads unless there is a clear need.

## Scalability Strategy

To handle 10x instruments and clients:

- throttle WebSocket pushes independently from price ticks
- batch quote updates per tick before sending to consumers
- keep recent trades and chart histories bounded
- avoid full chart history in every delta
- update DOM nodes in place on the frontend
- measure queue depth and drop stale quote updates if needed

The MVP should optimize for current state rather than perfect replay.

## Stability Strategy

- All async loops should log exceptions and shut down cleanly on cancellation.
- WebSocket disconnects should be normal, not error-level logs.
- Static assets should be served by `StaticFiles`, not hand-rolled path reads.
- The server should expose `/health`.
- Port should be configurable through environment variables.
- The app should not require internet after dependencies are installed, except
  for optional chart CDN assets. Prefer vendored or pinned frontend assets if
  the assignment is evaluated offline.

## Testing Strategy

Required tests:

- price generator produces valid bid, mid, ask values
- price generation is deterministic with the same seed
- simulator fills BUY at ask and SELL at bid
- client BUY makes the book short
- client SELL makes the book long
- adding, reducing, closing, and flipping positions calculate PnL correctly
- spread revenue accumulates by client and instrument
- client yield includes spread revenue on every trade
- snapshots do not mutate history
- metrics sampler appends one history point per cadence
- WebSocket snapshot and delta payloads match expected schema

Recommended commands:

```bash
make test
make lint
```

`make lint` should run a real static checker such as Ruff across `src` and
`tests`, not just compile one file.

## Build And Run

Recommended developer flow:

```bash
make install
make test
make run
```

`make run` should start the FastAPI app and print the dashboard URL. Host and
port should default to `127.0.0.1:8000` but allow overrides:

```bash
HOST=127.0.0.1 PORT=8765 make run
```

## Architecture Choices Considered

### Recommended: single-process async MVP

Pros:

- minimal setup
- easy to review
- deterministic and testable
- enough for 10x assignment scale with throttling
- clear upgrade path

Cons:

- no durable replay
- one process owns all state

### Alternative: in-process callbacks only

Pros:

- simplest possible implementation
- less code than queues

Cons:

- harder to reason about backpressure
- easier for slow consumers to block producers
- less explicit component boundaries

Use this only if implementation time is extremely constrained.

### Alternative: Redis/Kafka plus persistent database

Pros:

- production-like stream processing
- replay and multi-process scaling

Cons:

- too much setup for the assignment
- hurts reproducibility
- obscures the core risk logic

Do not use this for the MVP.

## Final Recommendation

Implement a single FastAPI process with async tasks, bounded queues, immutable
event models, a single book writer, a metrics sampler, and throttled WebSocket
publishing. This architecture directly satisfies the assignment while keeping
the code simple enough for reviewers to understand quickly.
