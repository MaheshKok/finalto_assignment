"""
Tests for the TradingSimulator.
Written from the contract: given a Quote, the simulator should produce
trades at the bid (client sell) or ask (client buy), with quantities
within the configured range.
"""

import time

from src.config import ClientConfig
from src.market_data.instruments import Quote
from src.trading.simulator import TradingSimulator
from src.trading.trade import Side, Trade


def _make_quote(mid: float = 100.0) -> Quote:
    return Quote(
        symbol="TEST/USD",
        bid=mid - 0.5,
        ask=mid + 0.5,
        mid=mid,
        timestamp=time.time(),
    )


class TestSimulatorTradeGeneration:
    def test_produces_trades_over_many_ticks(self) -> None:
        """With trade_probability=1.0, every tick should produce a trade."""
        clients = [ClientConfig("T001", "Test Client", 1.0, 100_000)]
        sim = TradingSimulator(clients=clients, seed=42)
        trades: list[Trade] = []
        sim.subscribe(trades.append)

        for _ in range(10):
            sim.on_quote(_make_quote())

        assert len(trades) == 10

    def test_zero_probability_produces_no_trades(self) -> None:
        clients = [ClientConfig("T001", "Test Client", 0.0, 100_000)]
        sim = TradingSimulator(clients=clients, seed=42)
        trades: list[Trade] = []
        sim.subscribe(trades.append)

        for _ in range(100):
            sim.on_quote(_make_quote())

        assert len(trades) == 0

    def test_trade_price_is_bid_or_ask(self) -> None:
        clients = [ClientConfig("T001", "Test Client", 1.0, 100_000)]
        sim = TradingSimulator(clients=clients, seed=42)
        trades: list[Trade] = []
        sim.subscribe(trades.append)

        q = _make_quote(mid=100.0)
        for _ in range(50):
            sim.on_quote(q)

        for t in trades:
            if t.side == Side.BUY:
                assert t.price == q.ask
            else:
                assert t.price == q.bid

    def test_quantity_is_multiple_of_10k(self) -> None:
        clients = [ClientConfig("T001", "Test Client", 1.0, 200_000)]
        sim = TradingSimulator(clients=clients, seed=42)
        trades: list[Trade] = []
        sim.subscribe(trades.append)

        for _ in range(50):
            sim.on_quote(_make_quote())

        for t in trades:
            assert t.quantity % 10_000 == 0
            assert 10_000 <= t.quantity <= 200_000

    def test_multiple_clients_generate_trades(self) -> None:
        clients = [
            ClientConfig("T001", "Client A", 1.0, 100_000),
            ClientConfig("T002", "Client B", 1.0, 100_000),
        ]
        sim = TradingSimulator(clients=clients, seed=42)
        trades: list[Trade] = []
        sim.subscribe(trades.append)

        sim.on_quote(_make_quote())

        client_ids = {t.client_id for t in trades}
        assert client_ids == {"T001", "T002"}

    def test_trade_ids_are_monotonic(self) -> None:
        clients = [ClientConfig("T001", "Test Client", 1.0, 100_000)]
        sim = TradingSimulator(clients=clients, seed=42)
        trades: list[Trade] = []
        sim.subscribe(trades.append)

        for _ in range(20):
            sim.on_quote(_make_quote())

        ids = [t.trade_id for t in trades]
        assert ids == sorted(ids)
        assert len(ids) == len(set(ids))  # all unique

    def test_spread_captured_is_positive(self) -> None:
        clients = [ClientConfig("T001", "Test Client", 1.0, 100_000)]
        sim = TradingSimulator(clients=clients, seed=42)
        trades: list[Trade] = []
        sim.subscribe(trades.append)

        for _ in range(20):
            sim.on_quote(_make_quote())

        for t in trades:
            assert t.spread_captured > 0

    def test_deterministic_with_same_seed(self) -> None:
        clients = [ClientConfig("T001", "Test Client", 0.5, 100_000)]
        sim1 = TradingSimulator(clients=clients, seed=99)
        sim2 = TradingSimulator(clients=clients, seed=99)
        trades1: list[Trade] = []
        trades2: list[Trade] = []
        sim1.subscribe(trades1.append)
        sim2.subscribe(trades2.append)

        q = _make_quote()
        for _ in range(50):
            sim1.on_quote(q)
            sim2.on_quote(q)

        assert len(trades1) == len(trades2)
        for t1, t2 in zip(trades1, trades2, strict=True):
            assert t1.side == t2.side
            assert t1.quantity == t2.quantity
