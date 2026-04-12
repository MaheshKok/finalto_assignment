"""
Async market data streamer that ticks all instrument price generators at a
fixed interval and pushes Quote objects to subscribers via an asyncio callback.
"""

import asyncio
import logging
import time
from collections.abc import Callable

from src.config import INSTRUMENTS, PRICE_TICK_INTERVAL_S, InstrumentConfig
from src.market_data.instruments import Quote
from src.market_data.price_generator import PriceGenerator

logger = logging.getLogger(__name__)

# time.monotonic() is immune to system clock adjustments and NTP jumps,
# making it the correct choice for measuring elapsed intervals.
_clock = time.monotonic

QuoteCallback = Callable[[Quote], None]


class MarketDataStreamer:
    """Drives price generation for all instruments and notifies subscribers.

    Usage:
        streamer = MarketDataStreamer()
        streamer.subscribe(my_callback)
        await streamer.run()  # runs until cancelled
    """

    def __init__(
        self,
        instruments: list[InstrumentConfig] | None = None,
        tick_interval: float = PRICE_TICK_INTERVAL_S,
    ) -> None:
        configs = instruments or INSTRUMENTS
        self._generators: dict[str, PriceGenerator] = {
            cfg.symbol: PriceGenerator(cfg) for cfg in configs
        }
        self._tick_interval = tick_interval
        self._subscribers: list[QuoteCallback] = []
        self._last_tick_time: float = _clock()

    def subscribe(self, callback: QuoteCallback) -> None:
        """Register a callback to receive every quote."""
        self._subscribers.append(callback)

    @property
    def generators(self) -> dict[str, PriceGenerator]:
        """Expose generators for read-only inspection (e.g. current mid)."""
        return self._generators

    async def run(self) -> None:
        """Tick all instruments at the configured interval forever.

        Designed to be run as an asyncio task; cancel the task to stop.
        """
        logger.info(
            "Market data streamer started — %d instruments, %.0f ms interval",
            len(self._generators),
            self._tick_interval * 1000,
        )
        self._last_tick_time = _clock()

        while True:
            now = _clock()
            dt = now - self._last_tick_time
            self._last_tick_time = now

            for generator in self._generators.values():
                quote = generator.next_quote(dt)
                for callback in self._subscribers:
                    callback(quote)

            await asyncio.sleep(self._tick_interval)
