"""Command-line entry point for the local terminal interface."""

from __future__ import annotations

import argparse
import sys

from private_ai_terminal.api.config import load_settings
from private_ai_terminal.tui.app import TuiApplication
from private_ai_terminal.tui.client import TuiApiClient


def build_parser() -> argparse.ArgumentParser:
    settings = load_settings()
    parser = argparse.ArgumentParser(
        prog="private-ai-tui",
        description="Local structured terminal interface for Private AI Terminal v4.2.",
    )
    parser.add_argument(
        "--base-url",
        default=f"http://{settings.host}:{settings.port}",
        help="Loopback backend URL. External hosts are rejected.",
    )
    parser.add_argument("--workspace", default="", help="Initial explicit Root workspace.")
    parser.add_argument("--conversation", default="", help="Initial conversation ID.")
    parser.add_argument("--model", default="", help="Initial model instance ID.")
    parser.add_argument("--turn", default="", help="Initial prepared turn ID.")
    parser.add_argument("--project", default="", help="Initial project ID.")
    parser.add_argument(
        "--runtime",
        choices=("fake", "acp_sidecar"),
        default=settings.cli_runtime_kind,
        help="Controlled runtime kind.",
    )
    parser.add_argument(
        "--command",
        action="append",
        default=[],
        help="Execute one structured TUI command non-interactively; may be repeated.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        client = TuiApiClient(args.base_url)
    except ValueError as exc:
        print(f"PTA-TUI-CONFIG-0400: {exc}", file=sys.stderr)
        return 2
    app = TuiApplication(client)
    app.state.selection.workspace_root = args.workspace
    app.state.selection.conversation_id = args.conversation
    app.state.selection.model_instance_id = args.model
    app.state.selection.turn_id = args.turn
    app.state.selection.project_id = args.project
    app.state.selection.runtime_kind = args.runtime
    if args.command:
        if not app.bootstrap():
            print(app.renderer.render(app.state))
            return 1
        for command in args.command:
            app.execute_line(command)
            if app.state.should_exit:
                break
        app._shutdown_active_session()
        print(app.renderer.render(app.state))
        return 0 if app.state.error is None else 1
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
