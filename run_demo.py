"""Single-command launcher for the Offline Token Authentication Lab."""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from src.cli import print_live_demo, run_and_save_experiments
from src.config import DEFAULT_HOST, DEFAULT_PORT


def _open_browser_later(url: str, delay_s: float = 1.0) -> None:
    time.sleep(delay_s)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Offline Token Authentication Lab - Web UI and CLI Demo Launcher"
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Run the live side-by-side rollback attack demo in the terminal",
    )
    parser.add_argument(
        "--benchmark",
        action="store_true",
        help="Run full T01-T10 security tests and performance benchmarks, saving to results/",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="Web UI bind host")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Web UI bind port")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the browser when starting the Web UI",
    )
    args = parser.parse_args()

    if args.cli:
        print_live_demo()
        return

    if args.benchmark:
        run_and_save_experiments(Path("results"))
        return

    url = f"http://{args.host}:{args.port}"
    print(f"Starting Offline Token Authentication Lab Web UI at {url}")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()

    uvicorn.run("src.web.app:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
