"""
Tests for the Trade model and Side enum.
"""

from src.trading.trade import Side, Trade


class TestSide:
    def test_buy_value(self) -> None:
        assert Side.BUY.value == "BUY"

    def test_sell_value(self) -> None:
        assert Side.SELL.value == "SELL"

    def test_enum_members(self) -> None:
        assert set(Side) == {Side.BUY, Side.SELL}


class TestTradeImmutability:
    def test_trade_is_frozen(self) -> None:
        trade = Trade(
            trade_id=1,
            client_id="C001",
            symbol="EUR/USD",
            side=Side.BUY,
            quantity=100_000,
            price=1.085,
            spread_captured=15.0,
            timestamp=1000.0,
        )
        try:
            trade.price = 2.0  # type: ignore[misc]
            assert False, "Should have raised FrozenInstanceError"
        except AttributeError:
            pass  # expected — dataclass is frozen

    def test_trade_fields(self) -> None:
        trade = Trade(
            trade_id=42,
            client_id="C002",
            symbol="GBP/USD",
            side=Side.SELL,
            quantity=200_000,
            price=1.263,
            spread_captured=40.0,
            timestamp=2000.0,
        )
        assert trade.trade_id == 42
        assert trade.client_id == "C002"
        assert trade.symbol == "GBP/USD"
        assert trade.side == Side.SELL
        assert trade.quantity == 200_000
        assert trade.price == 1.263
        assert trade.spread_captured == 40.0
        assert trade.timestamp == 2000.0
