"""
Instrument state representation used by the price generator and downstream
consumers. Each instance holds the current mid-price plus derived bid/ask.
"""

from dataclasses import dataclass

from src.config import InstrumentConfig


@dataclass(frozen=True)
class Quote:
    """An immutable price quote for a single instrument at a point in time."""

    symbol: str
    bid: float
    ask: float
    mid: float
    timestamp: float  # time.time() epoch seconds

    @property
    def spread(self) -> float:
        """Full bid-ask spread."""
        return self.ask - self.bid


def initial_quote(cfg: InstrumentConfig, timestamp: float) -> Quote:
    """Create the first quote for an instrument from its config."""
    return Quote(
        symbol=cfg.symbol,
        bid=cfg.initial_mid - cfg.half_spread,
        ask=cfg.initial_mid + cfg.half_spread,
        mid=cfg.initial_mid,
        timestamp=timestamp,
    )
