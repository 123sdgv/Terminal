"""Repository format checks that run without optional formatter binaries."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKED_SUFFIXES = {".py", ".md", ".json", ".yml", ".yaml", ".toml", ".html", ".txt", ".example"}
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


def should_check(path: Path) -> bool:
    relative_parts = path.relative_to(ROOT).parts
    if any(part in IGNORED_PARTS for part in relative_parts):
        return False
    return path.suffix in CHECKED_SUFFIXES or path.name == ".env.example"


def main() -> int:
    violations: list[str] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or not should_check(path):
            continue
        text = path.read_text(encoding="utf-8-sig")
        if "\r\n" in text:
            violations.append(f"{path.relative_to(ROOT)} uses CRLF line endings")
        if not text.endswith("\n"):
            violations.append(f"{path.relative_to(ROOT)} is missing final newline")
        for number, line in enumerate(text.splitlines(), start=1):
            if line.rstrip(" \t") != line:
                violations.append(f"{path.relative_to(ROOT)}:{number} has trailing whitespace")
            if "\t" in line and path.suffix not in {".txt"} and path.name != "Makefile":
                violations.append(f"{path.relative_to(ROOT)}:{number} contains a tab")
    if violations:
        print("Format check failed:")
        for violation in violations:
            print(f"- {violation}")
        return 1
    print("Format check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
