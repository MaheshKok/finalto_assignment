"""
Mock trading simulator that generates client trades against quoted prices.
Each price tick gives every client a random chance to trade, with random
direction and size. Trades are forwarded to subscribers via a callback.
"""

import itertools
import logging
from collections.abc import Callable

import numpy as np

from src.config import CLIENTS, ClientConfig
from src.market_data.instruments import Quote
from src.trading.trade import Side, Trade

logger = logging.getLogger(__name__)

TradeCallback = Callable[[Trade], None]


class TradingSimulator:
    """Consumes price quotes and randomly generates client trades.

    Wire this as a subscriber to MarketDataStreamer, then subscribe to its
    own output to receive Trade objects.
    """

    def __init__(
        self, clients: list[ClientConfig] | None = None, seed: int | None = None
    ) -> None:
        self._clients = clients or CLIENTS
        self._rng = np.random.default_rng(seed)
        self._trade_counter = itertools.count(1)
        self._subscribers: list[TradeCallback] = []

    def subscribe(self, callback: TradeCallback) -> None:
        """Register a callback to receive every trade."""
        self._subscribers.append(callback)

    def on_quote(self, quote: Quote) -> None:
        """Called on each price tick. Evaluates whether each client trades.

        This is the callback to pass to MarketDataStreamer.subscribe().
        """
        for client in self._clients:
            if self._rng.random() >= client.trade_probability:
                continue

            side = Side.BUY if self._rng.random() < 0.5 else Side.SELL
            # quantity as a random multiple of 10_000, up to max
            quantity = (
                int(self._rng.integers(1, client.max_quantity // 10_000 + 1)) * 10_000
            )

            if side == Side.BUY:
                price = quote.ask  # client lifts our ask
            else:
                price = quote.bid  # client hits our bid

            spread_captured = quote.spread / 2.0 * quantity

            trade = Trade(
                trade_id=next(self._trade_counter),
                client_id=client.client_id,
                symbol=quote.symbol,
                side=side,
                quantity=quantity,
                price=price,
                spread_captured=spread_captured,
                timestamp=quote.timestamp,
            )

            for callback in self._subscribers:
                callback(trade)
