"""
Immutable trade record produced by the trading simulator.
Each trade represents a client filling against our quoted bid or ask.
"""

from dataclasses import dataclass
from enum import Enum


class Side(Enum):
    """Trade direction from the client's perspective."""

    BUY = "BUY"
    SELL = "SELL"


@dataclass(frozen=True)
class Trade:
    """A single executed trade.

    Attributes:
        trade_id: Monotonically increasing identifier.
        client_id: Which client executed the trade.
        symbol: Instrument traded.
        side: BUY or SELL from the client's point of view.
        quantity: Notional amount in base currency units.
        price: Execution price (our ask if client buys, our bid if client sells).
        spread_captured: Spread revenue in notional currency (half_spread * quantity).
        timestamp: Epoch seconds when the trade occurred.
    """

    trade_id: int
    client_id: str
    symbol: str
    side: Side
    quantity: int
    price: float
    spread_captured: float
    timestamp: float
