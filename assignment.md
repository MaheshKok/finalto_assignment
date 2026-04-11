# Finalto Risk Management Dashboard — Assignment

## Objective

Build an MVP risk management dashboard visualizing the most important metrics
relevant to book management: PnL curve, monetization, client yield, and PnL
attribution.

## Simulation Model

Finalto shows bid/ask prices to a set of clients. Clients trade against these
prices and the resulting exposure lands on our book:

- **Client buys** -> we sell -> **we are short**
- **Client sells** -> we buy -> **we are long**

## Components

1. **Market Data Streamer** — streams bid/ask prices for mock instruments using
   random-walk price generation (geometric Brownian motion).
2. **Trading Simulator** — generates mock client trading activity against the
   streamed prices.
3. **Risk Dashboard** — subscribes to both feeds in real time and presents key
   book management metrics.

## Tracked Metrics

| Metric | Description |
|--------|-------------|
| PnL Curve | Running total PnL (realized + unrealized) over time |
| Monetization | Cumulative revenue from bid-ask spread capture |
| Client Yield | Per-client PnL contribution (identifies toxic vs profitable flow) |
| PnL Attribution | Breakdown of PnL by instrument |
| Position Summary | Current net exposure per instrument with mark-to-market value |
| Trade Feed | Live stream of recent trades |

## Evaluation Criteria (from brief)

- **Reproducibility** — clone, install, run with minimal steps
- **Stability** — zero runtime errors under normal operation
- **Performance** — real-time data reflection with no perceptible lag
- **Scalability** — handles 10x scale increase; throttling where needed
- **Readability** — simple, well-documented Python; no over-engineering
