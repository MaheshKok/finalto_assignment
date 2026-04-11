# Finalto Risk Management Dashboard

Real-time MVP risk dashboard for book management. Simulates FX market data,
client trading activity, and displays key risk metrics in an interactive web UI.

## Quick Start

```bash
make install   # installs all deps via uv (creates .venv + uv.lock)
make run       # starts the dashboard at http://127.0.0.1:8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (install: `curl -LsSf https://astral.sh/uv/install.sh | sh`)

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
| Monetization | Cumulative spread revenue from bid-ask spread capture |
| Client Yield | Bar chart of PnL per client (toxic vs profitable flow) |
| PnL Attribution | Donut chart breaking PnL down by instrument |
| Position Summary | Table of current net exposure, avg entry, and mark-to-market |
| Trade Feed | Live scrolling list of recent trades |
| Live Quotes | Current bid/ask for all instruments |

PnL Curve and Spread Revenue use TradingView lightweight-charts (crosshair,
pan, zoom, auto-scroll). Client Yield and PnL Attribution use Plotly.js.

## Architecture

```
MarketDataStreamer --quote--> TradingSimulator --trade--> Book
                    \--quote--> Book (mark-to-market)

Book.snapshot() --> WebSocket --> Browser
```

- **Backend**: FastAPI + uvicorn, async WebSocket push at 4 Hz
- **Frontend**: Vanilla HTML/CSS/JS + TradingView lightweight-charts + Plotly.js (CDN)
- **Streaming**: asyncio event loop, synchronous callback-based pub/sub
- **Thread safety**: Book uses a threading lock for concurrent read/write

See [docs/architecture.md](docs/architecture.md) for the full architecture
with Mermaid diagrams, data contracts, and scalability analysis.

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
tests/                    # 45 tests (pytest)
docs/
  architecture.md         # post-implementation architecture
  architect_claude.md     # pre-implementation design blueprint
```

## Development

```bash
make install   # install all deps (runtime + dev) via uv
make test      # run pytest
make lint      # ruff check (linting + import sorting)
make format    # ruff format + ruff check --fix
make clean     # remove .venv and caches
```

## Tooling

| Tool | Purpose |
|------|---------|
| [uv](https://docs.astral.sh/uv/) | Package management, virtual environment, lockfile |
| [ruff](https://docs.astral.sh/ruff/) | Linting (pycodestyle, pyflakes, isort, bugbear, simplify) + formatting |
| [pytest](https://docs.pytest.org/) | Test runner |

Dependencies are declared in `pyproject.toml`. Exact versions are locked in
`uv.lock` for reproducible installs.

## Configuration

All parameters are in `src/config.py`:

- **Instruments**: symbols, initial prices, spreads, volatilities
- **Clients**: IDs, names, trade probability, max quantity
- **Timing**: price tick interval (100 ms), dashboard push rate (250 ms)

To scale up (e.g. 10x), increase the number of instruments/clients in the
config lists. The server-side throttle (dashboard pushes at 4 Hz regardless
of tick rate) prevents the frontend from being overwhelmed.

## Design Decisions

- **Server-side throttle**: dashboard receives updates at 4 Hz, decoupled
  from the 10 Hz price tick rate. Scaling instruments does not increase
  WebSocket traffic.
- **Snapshot + delta protocol**: full state sent once on WebSocket connect,
  then lightweight deltas every 250 ms. Avoids chart flicker and keeps
  bandwidth under 2 KB/push.
- **Callback pub/sub**: simple, zero-dependency wiring. Each component
  subscribes to its upstream via a plain Python callable.
- **Immutable data models**: Quote and Trade are frozen dataclasses.
  Book is the only mutable state, protected by a lock.
- **No external DB or message broker**: everything runs in-process.
  The callback architecture could be swapped to Redis/Kafka without
  changing core logic.
