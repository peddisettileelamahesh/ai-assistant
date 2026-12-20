"""COSSITO AI - Windows 11 Personal AI Assistant Entry Point (Desktop & Local Web Companion)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.application import run
from app.web_server import DEFAULT_HOST, DEFAULT_PORT, run_web_server


def main() -> int:
    parser = argparse.ArgumentParser(description="COSSITO AI Launcher")
    parser.add_argument(
        "--web",
        action="store_true",
        help="Run the FastAPI local web companion server instead of the desktop window.",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Bind port (default: 8765)")
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent
    if args.web:
        run_web_server(project_root=project_root, host=args.host, port=args.port)
        return 0
    return run(project_root=project_root)


if __name__ == "__main__":
    sys.exit(main())
