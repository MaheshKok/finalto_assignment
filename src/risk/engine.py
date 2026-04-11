"""
Risk engine: wires together the market data streamer, trading simulator,
and book. Acts as the single orchestration point that main.py starts.
"""

import asyncio
import logging

from src.config import DASHBOARD_PUSH_INTERVAL_S
from src.market_data.instruments import Quote
from src.market_data.streamer import MarketDataStreamer
from src.risk.book import Book
from src.trading.simulator import TradingSimulator
from src.trading.trade import Trade

logger = logging.getLogger(__name__)


class RiskEngine:
    """Orchestrates streaming, trading, and book-keeping.

    Wiring::

        MarketDataStreamer --quote--> TradingSimulator --trade--> Book
                           \\--quote--> Book (for mark-to-market)
    """

    def __init__(self) -> None:
        self.book = Book()
        self.streamer = MarketDataStreamer()
        self.simulator = TradingSimulator()

        # Wire callbacks
        self.streamer.subscribe(self._on_quote)
        self.simulator.subscribe(self._on_trade)

    def _on_quote(self, quote: Quote) -> None:
        """Fan out each quote to both the simulator and the book."""
        self.book.on_quote(quote)
        self.simulator.on_quote(quote)

    def _on_trade(self, trade: Trade) -> None:
        """Forward each trade to the book."""
        self.book.on_trade(trade)

    async def run(self) -> None:
        """Start the market data streamer and history sampler."""
        logger.info("Risk engine starting")
        await asyncio.gather(self.streamer.run(), self._sample_history())

    async def _sample_history(self) -> None:
        """Record chart history at the dashboard cadence, independent of viewers."""
        while True:
            self.book.record_history_point()
            await asyncio.sleep(DASHBOARD_PUSH_INTERVAL_S)
