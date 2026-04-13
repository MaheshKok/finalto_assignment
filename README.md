# Finalto Risk Management Dashboard

Real-time MVP risk dashboard for FX book management. The app simulates market
data, client trading activity, and live book risk metrics in a browser UI.

## Quick Start

```bash
make run
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

### Prerequisites

- Python 3.12+
- `make`
- `curl` or `wget` if `uv` is not already installed

`make run` bootstraps `uv` when needed, installs dependencies, and starts the
dashboard. Use `make install` only when you want to set up dependencies without
starting the server.

## Docker

For a platform-agnostic run, use Docker Compose:

```bash
docker compose up --build
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The container binds the FastAPI server to `0.0.0.0` internally so Docker can
publish it to the host on port `8000`.

## What It Does

1. **Market Data Streamer** generates bid/ask prices for six FX pairs using a
   geometric Brownian motion random walk.
2. **Trading Simulator** generates mock client trades against those prices.
3. **Risk Engine** fans quotes and trades into the in-memory book and samples
   chart history on a fixed timer.
4. **Risk Dashboard** connects over WebSocket and renders live book metrics.

## Dashboard Metrics

| Metric | Description |
| --- | --- |
| PnL Curve | Total PnL over time, with realized PnL overlay |
| Monetization | Cumulative bid/ask spread revenue |
| Client Yield | Per-client PnL contribution for flow-quality review |
| PnL Attribution | PnL breakdown by instrument |
| Position Summary | Net exposure, average entry, mid, realized and unrealized PnL |
| Trade Feed | Recent simulated client trades |
| Live Quotes | Current bid/ask prices for all configured instruments |

The PnL and spread charts use `uPlot` for fast time-series rendering. Client
yield and instrument attribution use Plotly. Both frontend libraries are loaded
from CDNs, so the dashboard needs network access for the charts to render.

## Architecture

```text
MarketDataStreamer --quote--> TradingSimulator --trade--> Book
                    \--quote---------------------------> Book

RiskEngine --timer--> Book.record_history_point()

Browser --WebSocket--> Dashboard routes --> Book.snapshot()/Book.delta()
```

- **Backend**: FastAPI + uvicorn.
- **Core state**: `Book`, an in-memory position and PnL store protected by a lock.
- **Streaming model**: simple callback-based pub/sub between streamer, simulator, and engine.
- **Dashboard protocol**: initial full snapshot, then lightweight deltas.
- **History sampling**: `RiskEngine` samples chart history independently of viewer count.
- **Persistence**: intentionally omitted for the MVP. A production version would persist immutable trades, quotes, and sampled risk snapshots.

## Project Structure

```text
src/
  config.py               # instruments, clients, timing, server settings
  main.py                 # FastAPI application entry point
  market_data/
    instruments.py        # Quote dataclass
    price_generator.py    # GBM random-walk price generator
    streamer.py           # async quote tick loop
  trading/
    trade.py              # Trade dataclass and Side enum
    simulator.py          # mock client trade generation
  risk/
    book.py               # position tracking, PnL, spread revenue
    engine.py             # orchestration between streamer, simulator, and book
  dashboard/
    routes.py             # HTTP and WebSocket endpoints
    static/               # dashboard HTML, CSS, JavaScript
tests/                    # pytest suite
docs/                     # architecture/design notes
```

## Configuration

All tunable values live in [src/config.py](src/config.py):

- Instruments: symbols, starting mid prices, tick sizes, spreads, volatilities
- Clients: IDs, names, trade probabilities, max quantities
- Timing: price tick interval and dashboard push interval
- Server: host and port

Current defaults:

| Setting | Value |
| --- | --- |
| Price tick interval | `1.0s` |
| Dashboard push interval | `1.0s` |
| Instruments | `6` FX pairs |
| Clients | `5` mock clients |
| Trade feed cap | `200` rows |

To experiment with scale, increase the instrument/client lists or lower the
tick interval. Keep the dashboard push interval bounded so browser rendering
does not need to process every generated quote or trade.

## Development

```bash
make install    # bootstrap uv if needed and install dependencies
make run        # install dependencies and start the dashboard
make test       # install dependencies and run the pytest suite
make coverage   # install dependencies and run pytest with coverage reports
make lint       # install dependencies and run ruff checks
make format     # install dependencies and auto-fix lint issues
make clean      # remove local caches and generated coverage output
```

## Tooling

| Tool | Purpose |
| --- | --- |
| uv | Package management and virtual environment |
| pytest | Unit test runner |
| pytest-asyncio | Async test support |
| pytest-cov | Coverage reports |
| ruff | Linting, import sorting, and formatting |
| FastAPI / uvicorn | Web server and WebSocket runtime |

Dependencies are declared in [pyproject.toml](pyproject.toml) and locked in
[uv.lock](uv.lock).

## Design Decisions

- **In-memory book**: keeps the assignment focused on live risk calculations
  rather than persistence plumbing.
- **Callback wiring**: keeps quote and trade flow easy to follow for the MVP.
- **Viewer-independent history sampling**: chart history is sampled by the
  engine timer, not by every WebSocket request.
- **Snapshot plus delta updates**: hydrates charts once, then appends only new
  data points and trades.
- **Bounded UI data**: chart history uses bounded deques and the trade feed is capped.
- **No database**: derived book state is runtime-only. Persisting immutable
  trade and quote events would be the natural production upgrade.
