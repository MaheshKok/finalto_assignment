"""
Entry point for the Finalto risk management dashboard.
Starts the FastAPI server which in turn launches the market data streamer
and trading simulator as background asyncio tasks.
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

import uvicorn
from fastapi import FastAPI

from src.config import HOST, PORT
from src.dashboard.routes import router, set_book
from src.risk.engine import RiskEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

engine = RiskEngine()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Launch the risk engine on startup, cancel it on shutdown."""
    logger.info("Starting risk engine background task")
    task = asyncio.create_task(engine.run())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Finalto Risk Dashboard", lifespan=lifespan)
app.include_router(router)
set_book(engine.book)


def main() -> None:
    """Run the uvicorn server."""
    logger.info("Dashboard available at http://%s:%d", HOST, PORT)
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
