"""
Central configuration for the risk management dashboard.
All tunable parameters live here so the system can be scaled up or down
from a single place.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class InstrumentConfig:
    """Definition of a tradeable instrument with its initial pricing parameters."""

    symbol: str
    initial_mid: float
    tick_size: float
    half_spread: float
    volatility: float  # annualised, used by the random-walk generator


@dataclass(frozen=True)
class ClientConfig:
    """Definition of a mock client and their trading behaviour."""

    client_id: str
    name: str
    trade_probability: float  # chance of trading on each price tick (0-1)
    max_quantity: int  # maximum trade size


# ---------------------------------------------------------------------------
# Instruments — FX pairs with realistic-ish starting prices
# ---------------------------------------------------------------------------
INSTRUMENTS: list[InstrumentConfig] = [
    InstrumentConfig("EUR/USD", 1.0850, 0.00001, 0.00015, 0.08),
    InstrumentConfig("GBP/USD", 1.2630, 0.00001, 0.00020, 0.09),
    InstrumentConfig("USD/JPY", 149.50, 0.001, 0.015, 0.10),
    InstrumentConfig("AUD/USD", 0.6520, 0.00001, 0.00020, 0.10),
    InstrumentConfig("USD/CHF", 0.8830, 0.00001, 0.00018, 0.08),
    InstrumentConfig("EUR/GBP", 0.8590, 0.00001, 0.00015, 0.07),
]

# ---------------------------------------------------------------------------
# Clients — varying aggressiveness
# Probabilities are per-tick-per-instrument. At 1 Hz ticks with 6 instruments,
# total expected rate ~= sum(probs) * 6 trades/sec. Current sum ~0.12 gives
# ~0.7 trades/sec (~40/min) — realistic for 5 institutional clients vs 1 LP.
# ---------------------------------------------------------------------------
CLIENTS: list[ClientConfig] = [
    ClientConfig("C001", "Alpha Fund", 0.03, 500_000),
    ClientConfig("C002", "Beta Capital", 0.02, 300_000),
    ClientConfig("C003", "Gamma Trading", 0.04, 200_000),
    ClientConfig("C004", "Delta Partners", 0.015, 400_000),
    ClientConfig("C005", "Epsilon Corp", 0.025, 250_000),
]

# ---------------------------------------------------------------------------
# GBM annualisation (used by price_generator to convert wall-clock dt)
# ---------------------------------------------------------------------------
TRADING_DAYS_PER_YEAR: int = 252
TRADING_HOURS_PER_DAY: int = 8  # FX markets trade ~24 h but vol is quoted for ~8 h
SECONDS_PER_TRADING_YEAR: float = TRADING_DAYS_PER_YEAR * TRADING_HOURS_PER_DAY * 3600

# ---------------------------------------------------------------------------
# Timing — calibrated to feel like a real FX risk dashboard
#   - 1 Hz price ticks match typical retail/institutional top-of-book cadence
#   - 1 Hz dashboard push = one chart point per second (no intra-second jitter)
# ---------------------------------------------------------------------------
PRICE_TICK_INTERVAL_S: float = 1.0  # 1 second between price ticks (1 Hz)
DASHBOARD_PUSH_INTERVAL_S: float = 1.0  # dashboard refresh rate (1 Hz)
MAX_TRADE_FEED_LENGTH: int = 200  # keep last N trades in the live feed

# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------
HOST: str = "127.0.0.1"
PORT: int = 8000
