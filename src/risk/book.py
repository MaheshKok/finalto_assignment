"""
Book management: tracks positions, calculates PnL, and maintains the state
that the dashboard reads from. All mutations go through well-defined methods
so the state stays consistent.

Positions are tracked from *our* perspective:
  - Client BUY -> we SELL -> our position becomes more negative (short)
  - Client SELLS -> we BUY -> our position becomes more positive (long)
"""

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from src.config import MAX_TRADE_FEED_LENGTH
from src.market_data.instruments import Quote
from src.trading.trade import Side, Trade

HISTORY_MAXLEN: int = 2000


@dataclass
class PositionEntry:
    """Mutable position state for a single instrument.

    Fields:
        net_quantity: Signed quantity (positive = long, negative = short).
        avg_entry_price: Volume-weighted average entry price of the position.
        realized_pnl: PnL from closed portions of the position.
    """

    net_quantity: int = 0
    avg_entry_price: float = 0.0
    realized_pnl: float = 0.0


class Book:
    """Central book that ingests trades and price updates.

    Thread-safety: a lock protects all mutations, so the price-tick thread
    and the dashboard-read thread don't race.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._positions: dict[str, PositionEntry] = defaultdict(PositionEntry)
        self._client_pnl: dict[str, float] = defaultdict(float)
        self._total_spread_revenue: float = 0.0
        self._spread_revenue_by_instrument: dict[str, float] = defaultdict(float)
        self._latest_quotes: dict[str, Quote] = {}
        self._trade_count: int = 0
        self._trade_count_by_client: dict[str, int] = defaultdict(int)
        self._trade_count_by_instrument: dict[str, int] = defaultdict(int)
        self._recent_trades: list[dict] = []

        # Time-series for charts — deques auto-evict oldest entries
        self._pnl_history: deque[tuple[float, float]] = deque(maxlen=HISTORY_MAXLEN)
        self._realized_history: deque[tuple[float, float]] = deque(maxlen=HISTORY_MAXLEN)
        self._spread_history: deque[tuple[float, float]] = deque(maxlen=HISTORY_MAXLEN)

    # ------------------------------------------------------------------
    # Ingestion
    # ------------------------------------------------------------------

    def on_trade(self, trade: Trade) -> None:
        """Process an incoming trade and update positions.

        From our perspective, a client BUY means we sold (short), and a
        client SELL means we bought (long).
        """
        with self._lock:
            pos = self._positions[trade.symbol]
            our_quantity = -trade.quantity if trade.side == Side.BUY else trade.quantity

            if pos.net_quantity == 0:
                # Opening a new position
                pos.net_quantity = our_quantity
                pos.avg_entry_price = trade.price
            elif _same_sign(pos.net_quantity, our_quantity):
                # Adding to existing position — update average entry
                total_cost = pos.avg_entry_price * abs(pos.net_quantity) + trade.price * abs(
                    our_quantity
                )
                pos.net_quantity += our_quantity
                pos.avg_entry_price = total_cost / abs(pos.net_quantity)
            else:
                # Reducing or flipping position — realize PnL on the closed portion
                close_qty = min(abs(pos.net_quantity), abs(our_quantity))
                direction = 1 if pos.net_quantity > 0 else -1
                realized = direction * (trade.price - pos.avg_entry_price) * close_qty
                pos.realized_pnl += realized

                # Attribute realized PnL to client (from our perspective)
                self._client_pnl[trade.client_id] += realized

                # IMPORTANT: pos.net_quantity is still the PRE-trade value here.
                # _same_sign(remaining, pos.net_quantity) intentionally checks
                # against the old position to distinguish partial close (same
                # side) from a position flip (opposite side). Do not reorder.
                remaining = pos.net_quantity + our_quantity
                if remaining == 0:
                    pos.net_quantity = 0
                    pos.avg_entry_price = 0.0
                elif _same_sign(remaining, pos.net_quantity):
                    # Partially closed, same side — avg_entry stays
                    pos.net_quantity = remaining
                else:
                    # Flipped — the excess opens at the new price
                    pos.net_quantity = remaining
                    pos.avg_entry_price = trade.price

            self._client_pnl[trade.client_id] += trade.spread_captured
            self._total_spread_revenue += trade.spread_captured
            self._spread_revenue_by_instrument[trade.symbol] += trade.spread_captured
            self._trade_count += 1
            self._trade_count_by_client[trade.client_id] += 1
            self._trade_count_by_instrument[trade.symbol] += 1

            self._recent_trades.append(
                {
                    "id": trade.trade_id,
                    "client": trade.client_id,
                    "symbol": trade.symbol,
                    "side": trade.side.value,
                    "qty": trade.quantity,
                    "price": trade.price,
                    "ts": trade.timestamp,
                }
            )
            if len(self._recent_trades) > MAX_TRADE_FEED_LENGTH:
                self._recent_trades = self._recent_trades[-MAX_TRADE_FEED_LENGTH:]

    def on_quote(self, quote: Quote) -> None:
        """Update latest market price for mark-to-market calculations."""
        with self._lock:
            self._latest_quotes[quote.symbol] = quote

    # ------------------------------------------------------------------
    # Snapshot / Delta (read by the dashboard)
    # ------------------------------------------------------------------

    def _compute_core(
        self,
    ) -> tuple[list[dict], float, float, dict[str, float], dict[str, dict]]:
        """Shared position and quote computation used by both snapshot and delta.

        Must be called while holding self._lock.

        Returns:
            (positions, total_unrealized, total_realized, instrument_pnl, quotes)
        """
        positions: list[dict] = []
        total_unrealized = 0.0
        total_realized = 0.0
        instrument_pnl: dict[str, float] = {}

        for symbol, pos in self._positions.items():
            quote = self._latest_quotes.get(symbol)
            mid = quote.mid if quote else pos.avg_entry_price
            unrealized = 0.0
            if pos.net_quantity != 0:
                direction = 1 if pos.net_quantity > 0 else -1
                unrealized = direction * (mid - pos.avg_entry_price) * abs(pos.net_quantity)

            total_unrealized += unrealized
            total_realized += pos.realized_pnl
            instrument_pnl[symbol] = pos.realized_pnl + unrealized

            positions.append(
                {
                    "symbol": symbol,
                    "net_qty": pos.net_quantity,
                    "avg_entry": round(pos.avg_entry_price, 6),
                    "mid": round(mid, 6),
                    "unrealized": round(unrealized, 2),
                    "realized": round(pos.realized_pnl, 2),
                }
            )

        quotes = {
            sym: {
                "bid": round(q.bid, 6),
                "ask": round(q.ask, 6),
                "mid": round(q.mid, 6),
            }
            for sym, q in self._latest_quotes.items()
        }

        return positions, total_unrealized, total_realized, instrument_pnl, quotes

    def _append_history(self, now: float, total_pnl: float, total_realized: float) -> None:
        """Append a data point to all time-series histories.

        Must be called while holding self._lock. Deques auto-evict
        oldest entries when HISTORY_MAXLEN is exceeded.
        """
        self._pnl_history.append((now, round(total_pnl, 2)))
        self._realized_history.append((now, round(total_realized, 2)))
        self._spread_history.append((now, round(self._total_spread_revenue, 2)))

    def record_history_point(self) -> None:
        """Sample current book state into chart histories."""
        with self._lock:
            now = time.time()
            _, total_unrealized, total_realized, _, _ = self._compute_core()
            total_pnl = total_realized + total_unrealized
            self._append_history(now, total_pnl, total_realized)

    def snapshot(self) -> dict:
        """Return a full dashboard payload including all sampled history."""
        with self._lock:
            now = time.time()
            positions, total_unrealized, total_realized, instrument_pnl, quotes = (
                self._compute_core()
            )
            total_pnl = total_realized + total_unrealized

            return {
                "type": "snapshot",
                "ts": now,
                "total_pnl": round(total_pnl, 2),
                "total_realized": round(total_realized, 2),
                "total_unrealized": round(total_unrealized, 2),
                "total_spread_revenue": round(self._total_spread_revenue, 2),
                "trade_count": self._trade_count,
                "positions": positions,
                "pnl_history": list(self._pnl_history),
                "realized_history": list(self._realized_history),
                "spread_history": list(self._spread_history),
                "client_pnl": {k: round(v, 2) for k, v in self._client_pnl.items()},
                "instrument_pnl": {k: round(v, 2) for k, v in instrument_pnl.items()},
                "spread_by_instrument": {
                    k: round(v, 2) for k, v in self._spread_revenue_by_instrument.items()
                },
                "trade_count_by_client": dict(self._trade_count_by_client),
                "trade_count_by_instrument": dict(self._trade_count_by_instrument),
                "recent_trades": list(self._recent_trades[-50:]),
                "quotes": quotes,
            }

    def delta(self, last_trade_id: int) -> dict:
        """Return a lightweight update with only the latest data point.

        Skips the full history arrays. Includes only trades newer than
        *last_trade_id* so the client can append incrementally.
        """
        with self._lock:
            now = time.time()
            positions, total_unrealized, total_realized, instrument_pnl, quotes = (
                self._compute_core()
            )
            total_pnl = total_realized + total_unrealized

            new_trades = [t for t in self._recent_trades if t["id"] > last_trade_id]

            return {
                "type": "delta",
                "ts": now,
                "total_pnl": round(total_pnl, 2),
                "total_realized": round(total_realized, 2),
                "total_unrealized": round(total_unrealized, 2),
                "total_spread_revenue": round(self._total_spread_revenue, 2),
                "trade_count": self._trade_count,
                "positions": positions,
                "client_pnl": {k: round(v, 2) for k, v in self._client_pnl.items()},
                "instrument_pnl": {k: round(v, 2) for k, v in instrument_pnl.items()},
                "new_trades": new_trades,
                "quotes": quotes,
            }


def _same_sign(a: int, b: int) -> bool:
    """Return True if a and b are both positive or both negative."""
    return (a > 0 and b > 0) or (a < 0 and b < 0)
