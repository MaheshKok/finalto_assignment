"""Unit tests for the risk engine orchestration layer."""

import asyncio

import pytest

import src.risk.engine as engine_module
from src.market_data.instruments import Quote
from src.risk.engine import RiskEngine
from src.trading.trade import Side, Trade


def _quote() -> Quote:
    return Quote(
        symbol="EUR/USD",
        bid=1.0849,
        ask=1.0851,
        mid=1.0850,
        timestamp=1.0,
    )


def _trade() -> Trade:
    return Trade(
        trade_id=1,
        client_id="C001",
        symbol="EUR/USD",
        side=Side.BUY,
        quantity=100_000,
        price=1.0851,
        spread_captured=15.0,
        timestamp=1.0,
    )


class _BookSpy:
    def __init__(self) -> None:
        self.quotes: list[Quote] = []
        self.trades: list[Trade] = []
        self.history_samples = 0

    def on_quote(self, quote: Quote) -> None:
        self.quotes.append(quote)

    def on_trade(self, trade: Trade) -> None:
        self.trades.append(trade)

    def record_history_point(self) -> None:
        self.history_samples += 1


class _SimulatorSpy:
    def __init__(self) -> None:
        self.quotes: list[Quote] = []

    def on_quote(self, quote: Quote) -> None:
        self.quotes.append(quote)


def test_engine_wires_streamer_to_quotes_and_simulator_to_trades() -> None:
    engine = RiskEngine()

    assert engine._on_quote in engine.streamer._subscribers
    assert engine._on_trade in engine.simulator._subscribers


def test_on_quote_fans_out_to_book_and_simulator() -> None:
    engine = RiskEngine()
    book = _BookSpy()
    simulator = _SimulatorSpy()
    quote = _quote()
    engine.book = book  # type: ignore[assignment]
    engine.simulator = simulator  # type: ignore[assignment]

    engine._on_quote(quote)

    assert book.quotes == [quote]
    assert simulator.quotes == [quote]


def test_on_trade_forwards_to_book() -> None:
    engine = RiskEngine()
    book = _BookSpy()
    trade = _trade()
    engine.book = book  # type: ignore[assignment]

    engine._on_trade(trade)

    assert book.trades == [trade]


@pytest.mark.asyncio
async def test_sample_history_records_before_sleeping(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = RiskEngine()
    book = _BookSpy()
    engine.book = book  # type: ignore[assignment]
    sleep_calls: list[float] = []

    async def stop_after_first_sleep(delay: float) -> None:
        sleep_calls.append(delay)
        raise asyncio.CancelledError

    monkeypatch.setattr(engine_module.asyncio, "sleep", stop_after_first_sleep)

    with pytest.raises(asyncio.CancelledError):
        await engine._sample_history()

    assert book.history_samples == 1
    assert sleep_calls == [engine_module.DASHBOARD_PUSH_INTERVAL_S]
