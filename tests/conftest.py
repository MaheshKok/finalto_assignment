"""
Shared fixtures for the test suite.
"""

import pytest

from src.config import InstrumentConfig


@pytest.fixture
def sample_instrument() -> InstrumentConfig:
    """A simple instrument config for testing."""
    return InstrumentConfig(
        symbol="TEST/USD",
        initial_mid=100.0,
        tick_size=0.01,
        half_spread=0.5,
        volatility=0.10,
    )
