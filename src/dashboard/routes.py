"""
FastAPI routes for the risk dashboard: serves the static frontend and
provides a WebSocket endpoint that pushes book snapshots at a throttled rate.
"""

import asyncio
import json
import logging
from pathlib import Path

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from src.config import DASHBOARD_PUSH_INTERVAL_S
from src.risk.book import Book

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"

router = APIRouter()

# Set at startup by main.py — avoids circular imports
_book: Book | None = None


def set_book(book: Book) -> None:
    """Inject the book instance so routes can read snapshots."""
    global _book
    _book = book


@router.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    """Serve the single-page dashboard."""
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(content=html_path.read_text())


@router.get("/static/{filename}")
async def static_file(filename: str) -> HTMLResponse:
    """Serve JS and CSS assets."""
    file_path = STATIC_DIR / filename
    if not file_path.exists():
        return HTMLResponse(content="Not found", status_code=404)

    content = file_path.read_text()
    media_type = "text/css" if filename.endswith(".css") else "application/javascript"
    return HTMLResponse(content=content, media_type=media_type)


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    """Push book data to the connected dashboard at a throttled rate.

    First message is a full snapshot (with history arrays for chart
    hydration). All subsequent messages are lightweight deltas containing
    only the latest data point so the client can append incrementally
    without re-rendering entire charts.
    """
    await ws.accept()
    logger.info("Dashboard WebSocket connected")

    try:
        if _book is None:
            return

        # First push: full snapshot so the client can hydrate charts
        snapshot = _book.snapshot()
        await ws.send_text(json.dumps(snapshot))
        last_trade_id = _extract_last_trade_id(snapshot.get("recent_trades", []))
        await asyncio.sleep(DASHBOARD_PUSH_INTERVAL_S)

        # Subsequent pushes: lightweight deltas only
        while True:
            delta = _book.delta(last_trade_id)
            await ws.send_text(json.dumps(delta))
            new_trades = delta.get("new_trades", [])
            if new_trades:
                last_trade_id = new_trades[-1]["id"]
            await asyncio.sleep(DASHBOARD_PUSH_INTERVAL_S)
    except WebSocketDisconnect:
        logger.info("Dashboard WebSocket disconnected")
    except Exception:
        logger.exception("WebSocket error")


def _extract_last_trade_id(trades: list[dict]) -> int:
    """Return the highest trade id from a list of trade dicts, or 0."""
    if not trades:
        return 0
    return max(t["id"] for t in trades)
