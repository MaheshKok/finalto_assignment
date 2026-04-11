# Finalto Risk Management Dashboard

Real-time MVP risk dashboard for book management. Simulates FX market data,
client trading activity, and displays key risk metrics in an interactive web UI.

## Quick Start

```bash
make install   # creates .venv and installs dependencies
make run       # starts the dashboard at http://127.0.0.1:8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

## What It Does

1. **Market Data Streamer** generates bid/ask prices for 6 FX pairs using
   geometric Brownian motion (random walk), ticking every 100 ms.
2. **Trading Simulator** generates mock client trades against the streamed
   prices. Five clients with different trading frequencies and sizes.
3. **Risk Dashboard** connects via WebSocket and displays real-time metrics.

## Dashboard Metrics

| Metric | Description |
|--------|-------------|
| PnL Curve | Total PnL (realized + unrealized) over time, with realized overlay |
| Monetization | Cumulative spread revenue — what we earn from the bid-ask spread |
| Client Yield | Bar chart of PnL per client — identifies toxic vs profitable flow |
| PnL Attribution | Donut chart breaking PnL down by instrument |
| Position Summary | Table of current net exposure, avg entry, and mark-to-market |
| Trade Feed | Live scrolling list of recent trades |
| Live Quotes | Current bid/ask for all instruments |

All charts are interactive (hover for values, zoom, pan) via Plotly.js.

## Architecture

```
MarketDataStreamer --quote--> TradingSimulator --trade--> Book
                    \--quote--> Book (mark-to-market)

Book.snapshot() --> WebSocket --> Browser (Plotly.js)
```

- **Backend**: FastAPI + uvicorn with async WebSocket push at 4 Hz
- **Frontend**: Vanilla HTML/CSS/JS + Plotly.js (CDN)
- **Streaming**: asyncio event loop, callback-based pub/sub
- **Thread safety**: Book uses a threading lock for concurrent read/write

## Project Structure

```
src/
  config.py               # all tunable parameters
  main.py                 # FastAPI app entry point
  market_data/
    instruments.py        # Quote dataclass
    price_generator.py    # GBM random-walk engine
    streamer.py           # async tick loop
  trading/
    trade.py              # Trade dataclass + Side enum
    simulator.py          # mock client trade generation
  risk/
    book.py               # position tracking, PnL, spread revenue
    engine.py             # wires streamer -> simulator -> book
  dashboard/
    routes.py             # HTTP + WebSocket endpoints
    static/               # HTML, CSS, JS
tests/
  test_price_generator.py
  test_book.py
  test_trade.py
  test_simulator.py
```

## Running Tests

```bash
make test
```

41 tests covering price generation, book position/PnL logic, trade model,
and simulator behaviour.

## Configuration

All parameters are in `src/config.py`:

- **Instruments**: symbols, initial prices, spreads, volatilities
- **Clients**: IDs, names, trade probability, max quantity
- **Timing**: price tick interval (100 ms), dashboard push rate (250 ms)

To scale up (e.g. 10x), increase the number of instruments/clients in the
config lists. The server-side throttle (dashboard pushes at 4 Hz regardless
of tick rate) prevents the frontend from being overwhelmed.

## Design Decisions

- **Server-side throttle**: the dashboard receives snapshots at 4 Hz,
  decoupled from the 10 Hz price tick rate. Scaling the tick rate or number
  of instruments does not increase WebSocket traffic.
- **Callback pub/sub**: simple, zero-dependency approach. Each component
  subscribes to the one upstream via a plain Python callable.
- **Immutable data models**: Quote and Trade are frozen dataclasses.
  Book is the only mutable state, protected by a lock.
- **No external DB or message broker**: everything runs in-process for
  simplicity. The architecture (pub/sub callbacks) could be swapped to
  Redis/Kafka without changing the core logic.

## Requirements

- Python 3.12+
- See `requirements.txt` for dependencies (FastAPI, uvicorn, numpy, etc.)
