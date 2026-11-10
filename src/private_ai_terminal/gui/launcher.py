"""Production-safe loopback launcher for the local graphical interface."""

from __future__ import annotations

import argparse
import ipaddress
import socket
import threading
import time
import webbrowser

import uvicorn

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import load_settings


_LOOPBACK_NAMES = {"localhost"}


def is_loopback_host(host: str) -> bool:
    """Return True only for literal or named loopback hosts."""

    normalized = host.strip().strip("[]").lower()
    if normalized in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def build_parser(default_host: str, default_port: int) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="private-ai-gui",
        description="Launch the loopback-only Private AI Terminal graphical interface.",
    )
    parser.add_argument("--host", default=default_host, help="Loopback host only.")
    parser.add_argument("--port", type=int, default=default_port, help="Local backend port.")
    parser.add_argument("--path", default="/", help="Page to open, for example /lite.")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the system browser.")
    parser.add_argument("--access-log", action="store_true", help="Enable Uvicorn access logging.")
    return parser


def _browser_url(host: str, port: int) -> str:
    rendered = f"[{host}]" if ":" in host and not host.startswith("[") else host
    return f"http://{rendered}:{port}/"


def _open_when_ready(host: str, port: int, url: str, *, timeout_seconds: float = 20.0) -> None:
    connect_host = "::1" if host in {"::1", "[::1]"} else "127.0.0.1" if host == "localhost" else host
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((connect_host.strip("[]"), port), timeout=0.4):
                webbrowser.open_new_tab(url)
                return
        except OSError:
            time.sleep(0.15)


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    args = build_parser(settings.host, settings.port).parse_args(argv)
    if not is_loopback_host(args.host):
        raise SystemExit("PTA-GUI-CONFIG-0400: GUI host must be loopback-only.")
    if not 1 <= args.port <= 65535:
        raise SystemExit("PTA-GUI-CONFIG-0400: GUI port must be between 1 and 65535.")

    url = _browser_url(args.host, args.port) + str(args.path).lstrip("/")
    if not args.no_browser:
        threading.Thread(
            target=_open_when_ready,
            args=(args.host, args.port, url),
            daemon=True,
            name="private-ai-gui-browser",
        ).start()

    app = create_app(settings)
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        reload=False,
        access_log=args.access_log,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
