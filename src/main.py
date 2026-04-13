"""
Entry point for the Finalto risk management dashboard.
Starts the FastAPI server which in turn launches the market data streamer
and trading simulator as background asyncio tasks.
"""

import argparse
import logging
from collections.abc import Sequence

import uvicorn

from src.app import create_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

app = create_app()


def _port_number(value: str) -> int:
    """Parse and validate a TCP port number."""
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer") from exc

    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")

    return port


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments for the dashboard server."""
    parser = argparse.ArgumentParser(
        description="Run the Finalto risk management dashboard server.",
    )
    parser.add_argument(
        "--host",
        default="localhost",
        help="Host interface to bind the server to (default: localhost).",
    )
    parser.add_argument(
        "--port",
        type=_port_number,
        default=8000,
        help="TCP port to listen on (default: 8000).",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the uvicorn server and return a process exit code."""
    args = parse_args(argv)
    logger.info("Dashboard available at http://%s:%d", args.host, args.port)

    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    except Exception:
        logger.exception("Failed to start dashboard server")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
