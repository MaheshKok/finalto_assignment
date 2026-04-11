"""
Random-walk price generator using geometric Brownian motion.
Produces a stream of Quote objects for each configured instrument,
simulating realistic FX mid-price evolution with a fixed spread overlay.
"""

import math
import time

import numpy as np

from src.config import InstrumentConfig
from src.market_data.instruments import Quote


class PriceGenerator:
    """Generates the next quote for an instrument via a GBM random walk.

    The mid-price follows:
        S(t+dt) = S(t) * exp((mu - 0.5*sigma^2)*dt + sigma*sqrt(dt)*Z)
    where Z ~ N(0,1), mu=0 (no drift), and sigma is annualised volatility.
    """

    def __init__(self, config: InstrumentConfig, seed: int | None = None) -> None:
        self._config = config
        self._rng = np.random.default_rng(seed)
        self._current_mid: float = config.initial_mid

    @property
    def current_mid(self) -> float:
        """Return the latest mid-price without advancing the walk."""
        return self._current_mid

    def next_quote(self, dt: float) -> Quote:
        """Advance the random walk by *dt* seconds and return a new Quote.

        Args:
            dt: elapsed wall-clock seconds since the last tick.

        Returns:
            A new immutable Quote with updated bid/ask/mid.
        """
        sigma = self._config.volatility
        # annualise dt (trading year ~252 days, ~8h/day)
        dt_annual = dt / (252 * 8 * 3600)
        shock = self._rng.standard_normal()
        log_return = -0.5 * sigma**2 * dt_annual + sigma * math.sqrt(dt_annual) * shock
        self._current_mid *= math.exp(log_return)

        half = self._config.half_spread
        now = time.time()
        return Quote(
            symbol=self._config.symbol,
            bid=self._current_mid - half,
            ask=self._current_mid + half,
            mid=self._current_mid,
            timestamp=now,
        )

    def reset(self, mid: float | None = None) -> None:
        """Reset the generator, optionally to a specific mid-price."""
        self._current_mid = mid if mid is not None else self._config.initial_mid
