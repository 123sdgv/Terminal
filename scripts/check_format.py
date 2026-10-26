"""Repository format checks that run without optional formatter binaries."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKED_SUFFIXES = {".py", ".ps1", ".bat", ".cmd", ".md", ".json", ".yml", ".yaml", ".toml", ".html", ".txt", ".example"}
IGNORED_PARTS = {
    ".git",
    ".venv",
    ".venv-linux",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "private_ai_terminal.egg-info",
}
ARCHIVAL_FORMAT_EXCEPTIONS = {Path("docs/session_handoffs/PRE_CLI_HANDOFF_20260720.md")}


def should_check(path: Path, *, root: Path = ROOT) -> bool:
    relative_parts = path.relative_to(root).parts
    if any(part in IGNORED_PARTS for part in relative_parts):
        return False
    if Path(*relative_parts) in ARCHIVAL_FORMAT_EXCEPTIONS:
        return False
    return path.suffix in CHECKED_SUFFIXES or path.name == ".env.example"


def check_repository(root: Path = ROOT) -> list[str]:
    violations: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or not should_check(path, root=root):
            continue
        text = path.read_text(encoding="utf-8-sig")
        relative_path = path.relative_to(root)
        relative = relative_path.as_posix()
        if "\r\n" in text:
            violations.append(f"{relative} uses CRLF line endings")
        if not text.endswith("\n"):
            violations.append(f"{relative} is missing final newline")
        for number, line in enumerate(text.splitlines(), start=1):
            if line.rstrip(" \t") != line:
                violations.append(f"{relative}:{number} has trailing whitespace")
            if "\t" in line and path.suffix not in {".txt"} and path.name != "Makefile":
                violations.append(f"{relative}:{number} contains a tab")
    return violations


def main() -> int:
    violations = check_repository()
    if violations:
        print("Format check failed:")
        for violation in violations:
            print(f"- {violation}")
        return 1
    print("Format check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
