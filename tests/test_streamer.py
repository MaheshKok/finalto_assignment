"""Unit tests for the market data streamer."""

import asyncio

import pytest

import src.market_data.streamer as streamer_module
from src.config import InstrumentConfig
from src.market_data.instruments import Quote
from src.market_data.streamer import MarketDataStreamer


def _instrument(symbol: str) -> InstrumentConfig:
    return InstrumentConfig(
        symbol=symbol,
        initial_mid=100.0,
        tick_size=0.01,
        half_spread=0.5,
        volatility=0.10,
    )


def _quote(symbol: str) -> Quote:
    return Quote(
        symbol=symbol,
        bid=99.5,
        ask=100.5,
        mid=100.0,
        timestamp=1.0,
    )


class _GeneratorSpy:
    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.dt_values: list[float] = []

    def next_quote(self, dt: float) -> Quote:
        self.dt_values.append(dt)
        return _quote(self.symbol)


def test_streamer_builds_one_generator_per_instrument() -> None:
    instruments = [_instrument("EUR/USD"), _instrument("GBP/USD")]

    streamer = MarketDataStreamer(instruments=instruments, tick_interval=0.25)

    assert set(streamer.generators) == {"EUR/USD", "GBP/USD"}
    assert streamer._tick_interval == 0.25


def test_subscribe_registers_quote_callback() -> None:
    streamer = MarketDataStreamer(instruments=[_instrument("EUR/USD")])
    received: list[Quote] = []

    streamer.subscribe(received.append)

    assert streamer._subscribers == [received.append]


@pytest.mark.asyncio
async def test_run_publishes_one_quote_per_generator_to_each_subscriber(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock_values = iter([9.0, 10.0, 10.5])
    monkeypatch.setattr(streamer_module, "_clock", lambda: next(clock_values))
    streamer = MarketDataStreamer(instruments=[_instrument("EUR/USD")], tick_interval=0.25)
    eur_generator = _GeneratorSpy("EUR/USD")
    gbp_generator = _GeneratorSpy("GBP/USD")
    streamer._generators = {
        "EUR/USD": eur_generator,  # type: ignore[dict-item]
        "GBP/USD": gbp_generator,  # type: ignore[dict-item]
    }
    first_subscriber: list[Quote] = []
    second_subscriber: list[Quote] = []
    sleep_calls: list[float] = []
    streamer.subscribe(first_subscriber.append)
    streamer.subscribe(second_subscriber.append)

    async def stop_after_first_sleep(delay: float) -> None:
        sleep_calls.append(delay)
        raise asyncio.CancelledError

    monkeypatch.setattr(streamer_module.asyncio, "sleep", stop_after_first_sleep)

    with pytest.raises(asyncio.CancelledError):
        await streamer.run()

    assert [quote.symbol for quote in first_subscriber] == ["EUR/USD", "GBP/USD"]
    assert [quote.symbol for quote in second_subscriber] == ["EUR/USD", "GBP/USD"]
    assert eur_generator.dt_values == [0.5]
    assert gbp_generator.dt_values == [0.5]
    assert sleep_calls == [0.25]
