import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress  # suppress used in lifespan()

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from src.dashboard.routes import STATIC_DIR, router, set_book
from src.risk.engine import RiskEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)


engine = RiskEngine()


def create_app() -> FastAPI:
    app = FastAPI(title="Finalto Risk Dashboard", lifespan=lifespan)
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    set_book(engine.book)
    return app


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Launch the risk engine on startup, cancel it on shutdown."""
    logger.info("Starting risk engine background task")
    task = asyncio.create_task(engine.run())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
