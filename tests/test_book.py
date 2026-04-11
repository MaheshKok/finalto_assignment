"""
Tests for the Book (position tracking and PnL calculation).
Written from the contract: Book.on_trade() updates positions from our
perspective (client buy = we short), and snapshot() returns consistent
mark-to-market PnL.
"""

import time

import pytest

from src.market_data.instruments import Quote
from src.risk.book import Book, _same_sign
from src.trading.trade import Side, Trade


def _make_trade(
    symbol: str = "TEST/USD",
    side: Side = Side.BUY,
    quantity: int = 100_000,
    price: float = 100.0,
    client_id: str = "C001",
    trade_id: int = 1,
) -> Trade:
    return Trade(
        trade_id=trade_id,
        client_id=client_id,
        symbol=symbol,
        side=side,
        quantity=quantity,
        price=price,
        spread_captured=50.0,
        timestamp=time.time(),
    )


def _make_quote(symbol: str = "TEST/USD", mid: float = 100.0) -> Quote:
    return Quote(
        symbol=symbol,
        bid=mid - 0.5,
        ask=mid + 0.5,
        mid=mid,
        timestamp=time.time(),
    )


class TestSameSign:
    def test_both_positive(self) -> None:
        assert _same_sign(1, 2) is True

    def test_both_negative(self) -> None:
        assert _same_sign(-1, -2) is True

    def test_mixed_signs(self) -> None:
        assert _same_sign(1, -1) is False
        assert _same_sign(-1, 1) is False

    def test_zero_is_neither(self) -> None:
        assert _same_sign(0, 1) is False
        assert _same_sign(1, 0) is False
        assert _same_sign(0, 0) is False


class TestBookPositionDirection:
    """Client BUY -> we are short, Client SELL -> we are long."""

    def test_client_buy_makes_us_short(self) -> None:
        book = Book()
        book.on_quote(_make_quote())
        book.on_trade(_make_trade(side=Side.BUY, quantity=100_000))
        snap = book.snapshot()
        pos = snap["positions"][0]
        assert pos["net_qty"] == -100_000

    def test_client_sell_makes_us_long(self) -> None:
        book = Book()
        book.on_quote(_make_quote())
        book.on_trade(_make_trade(side=Side.SELL, quantity=100_000))
        snap = book.snapshot()
        pos = snap["positions"][0]
        assert pos["net_qty"] == 100_000


class TestBookPnL:
    """PnL calculation correctness."""

    def test_unrealized_pnl_long_position_price_up(self) -> None:
        book = Book()
        book.on_quote(_make_quote(mid=100.0))
        book.on_trade(_make_trade(side=Side.SELL, quantity=100_000, price=100.0))
        # Price moves up — we are long, so unrealized PnL should be positive
        book.on_quote(_make_quote(mid=101.0))
        snap = book.snapshot()
        pos = snap["positions"][0]
        assert pos["unrealized"] == pytest.approx(100_000.0, abs=1)

    def test_unrealized_pnl_short_position_price_up(self) -> None:
        book = Book()
        book.on_quote(_make_quote(mid=100.0))
        book.on_trade(_make_trade(side=Side.BUY, quantity=100_000, price=100.0))
        # Price moves up — we are short, so unrealized PnL should be negative
        book.on_quote(_make_quote(mid=101.0))
        snap = book.snapshot()
        pos = snap["positions"][0]
        assert pos["unrealized"] == pytest.approx(-100_000.0, abs=1)

    def test_realized_pnl_on_position_close(self) -> None:
        book = Book()
        book.on_quote(_make_quote(mid=100.0))
        # Open long: client sells at 100
        book.on_trade(
            _make_trade(side=Side.SELL, quantity=100_000, price=100.0, trade_id=1)
        )
        # Close long: client buys at 102 (we sell at 102)
        book.on_trade(
            _make_trade(side=Side.BUY, quantity=100_000, price=102.0, trade_id=2)
        )
        snap = book.snapshot()
        pos = snap["positions"][0]
        # We bought at 100, sold at 102, realized = +200_000
        assert pos["realized"] == pytest.approx(200_000.0, abs=1)
        assert pos["net_qty"] == 0

    def test_no_pnl_on_empty_book(self) -> None:
        book = Book()
        snap = book.snapshot()
        assert snap["total_pnl"] == 0.0
        assert snap["total_realized"] == 0.0
        assert snap["total_unrealized"] == 0.0


class TestBookSpreadRevenue:
    def test_spread_revenue_accumulates(self) -> None:
        book = Book()
        book.on_quote(_make_quote())
        book.on_trade(_make_trade(trade_id=1))
        book.on_trade(_make_trade(trade_id=2))
        snap = book.snapshot()
        assert snap["total_spread_revenue"] == pytest.approx(100.0)  # 50 each


class TestBookSnapshot:
    def test_snapshot_contains_required_keys(self) -> None:
        book = Book()
        snap = book.snapshot()
        required = {
            "ts",
            "total_pnl",
            "total_realized",
            "total_unrealized",
            "total_spread_revenue",
            "trade_count",
            "positions",
            "pnl_history",
            "spread_history",
            "client_pnl",
            "instrument_pnl",
            "recent_trades",
            "quotes",
        }
        assert required.issubset(snap.keys())

    def test_pnl_history_grows(self) -> None:
        book = Book()
        book.snapshot()
        book.snapshot()
        book.snapshot()
        snap = book.snapshot()
        assert len(snap["pnl_history"]) == 4

    def test_trade_count_matches(self) -> None:
        book = Book()
        book.on_quote(_make_quote())
        for i in range(10):
            book.on_trade(_make_trade(trade_id=i + 1))
        snap = book.snapshot()
        assert snap["trade_count"] == 10
