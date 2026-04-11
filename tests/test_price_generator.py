"""
Tests for the random-walk price generator.
Written from the contract: given an InstrumentConfig and a time step,
PriceGenerator.next_quote() must return a Quote with valid bid < mid < ask,
and the mid must evolve stochastically while the spread stays fixed.
"""

import time

import pytest

from src.config import InstrumentConfig
from src.market_data.instruments import initial_quote
from src.market_data.price_generator import PriceGenerator


class TestInitialQuote:
    """Tests for the initial_quote factory function."""

    def test_bid_less_than_ask(self, sample_instrument: InstrumentConfig) -> None:
        q = initial_quote(sample_instrument, time.time())
        assert q.bid < q.ask

    def test_mid_is_centered(self, sample_instrument: InstrumentConfig) -> None:
        q = initial_quote(sample_instrument, time.time())
        assert q.mid == pytest.approx(sample_instrument.initial_mid)
        assert q.mid == pytest.approx((q.bid + q.ask) / 2.0, abs=1e-10)

    def test_spread_equals_twice_half_spread(
        self, sample_instrument: InstrumentConfig
    ) -> None:
        q = initial_quote(sample_instrument, time.time())
        assert q.spread == pytest.approx(2 * sample_instrument.half_spread)

    def test_symbol_matches_config(self, sample_instrument: InstrumentConfig) -> None:
        q = initial_quote(sample_instrument, time.time())
        assert q.symbol == sample_instrument.symbol


class TestPriceGenerator:
    """Tests for PriceGenerator.next_quote()."""

    def test_first_quote_near_initial_mid(
        self, sample_instrument: InstrumentConfig
    ) -> None:
        gen = PriceGenerator(sample_instrument, seed=42)
        q = gen.next_quote(dt=0.1)
        # With a tiny dt the mid should barely move from 100.0
        assert abs(q.mid - 100.0) < 5.0

    def test_spread_remains_constant(self, sample_instrument: InstrumentConfig) -> None:
        gen = PriceGenerator(sample_instrument, seed=42)
        for _ in range(100):
            q = gen.next_quote(dt=0.1)
            assert q.spread == pytest.approx(
                2 * sample_instrument.half_spread, abs=1e-10
            )

    def test_bid_always_below_ask(self, sample_instrument: InstrumentConfig) -> None:
        gen = PriceGenerator(sample_instrument, seed=7)
        for _ in range(500):
            q = gen.next_quote(dt=0.1)
            assert q.bid < q.ask

    def test_mid_changes_over_time(self, sample_instrument: InstrumentConfig) -> None:
        gen = PriceGenerator(sample_instrument, seed=42)
        mids = [gen.next_quote(dt=0.1).mid for _ in range(100)]
        # Not all values should be identical — the walk must move
        assert len(set(round(m, 8) for m in mids)) > 1

    def test_deterministic_with_same_seed(
        self, sample_instrument: InstrumentConfig
    ) -> None:
        gen1 = PriceGenerator(sample_instrument, seed=123)
        gen2 = PriceGenerator(sample_instrument, seed=123)
        for _ in range(50):
            q1 = gen1.next_quote(dt=0.1)
            q2 = gen2.next_quote(dt=0.1)
            assert q1.mid == pytest.approx(q2.mid)

    def test_different_seeds_diverge(self, sample_instrument: InstrumentConfig) -> None:
        gen1 = PriceGenerator(sample_instrument, seed=1)
        gen2 = PriceGenerator(sample_instrument, seed=2)
        mids1 = [gen1.next_quote(dt=0.1).mid for _ in range(50)]
        mids2 = [gen2.next_quote(dt=0.1).mid for _ in range(50)]
        # At least some values should differ
        assert any(abs(a - b) > 1e-12 for a, b in zip(mids1, mids2))

    def test_reset_restores_initial_mid(
        self, sample_instrument: InstrumentConfig
    ) -> None:
        gen = PriceGenerator(sample_instrument, seed=42)
        for _ in range(50):
            gen.next_quote(dt=0.1)
        gen.reset()
        assert gen.current_mid == sample_instrument.initial_mid

    def test_reset_to_custom_mid(self, sample_instrument: InstrumentConfig) -> None:
        gen = PriceGenerator(sample_instrument, seed=42)
        gen.reset(mid=200.0)
        assert gen.current_mid == 200.0

    def test_mid_stays_positive(self, sample_instrument: InstrumentConfig) -> None:
        """GBM should keep prices positive."""
        gen = PriceGenerator(sample_instrument, seed=42)
        for _ in range(1000):
            q = gen.next_quote(dt=0.1)
            assert q.mid > 0

    def test_zero_dt_produces_no_movement(
        self, sample_instrument: InstrumentConfig
    ) -> None:
        gen = PriceGenerator(sample_instrument, seed=42)
        initial = gen.current_mid
        q = gen.next_quote(dt=0.0)
        # With dt=0, the exponential term should be exp(0)=1, so mid unchanged
        assert q.mid == pytest.approx(initial, abs=1e-12)
