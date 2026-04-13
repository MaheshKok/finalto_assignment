"""
Entry point for the Finalto risk management dashboard.
Starts the FastAPI server which in turn launches the market data streamer
and trading simulator as background asyncio tasks.
"""

import logging

import uvicorn

from app import create_app
from src.config import HOST, PORT

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

app = create_app()


def main() -> None:
    """Run the uvicorn server."""
    logger.info(f"Dashboard available at http://{HOST}:{PORT}")
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
