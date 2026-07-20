"""Static safety checks for the M01 skeleton."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IGNORED_PARTS = {
    ".git",
    ".venv",
    ".venv-linux",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}
SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}", re.IGNORECASE),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]
FORBIDDEN_RUNTIME_IMPORTS = {"requests"}
PROTECTED_DB_WORDS: set[str] = set()


def iter_files() -> list[Path]:
    files: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative_parts = path.relative_to(ROOT).parts
        if any(part in IGNORED_PARTS for part in relative_parts):
            continue
        files.append(path)
    return files


def check_python_ast(path: Path, violations: list[str]) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Pass):
            violations.append(f"{path.relative_to(ROOT)} contains pass statement")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in FORBIDDEN_RUNTIME_IMPORTS:
                    violations.append(f"{path.relative_to(ROOT)} imports {alias.name}")
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in FORBIDDEN_RUNTIME_IMPORTS:
                violations.append(f"{path.relative_to(ROOT)} imports from {node.module}")


def main() -> int:
    violations: list[str] = []
    for path in iter_files():
        if path.suffix in {".py", ".md", ".json", ".toml", ".yml", ".yaml", ".html", ".css", ".js"} or path.name == ".env.example":
            text = path.read_text(encoding="utf-8-sig")
            for pattern in SECRET_PATTERNS:
                if pattern.search(text):
                    violations.append(f"{path.relative_to(ROOT)} contains a secret-like value")
            if re.search(r"\b" + "TO" + "DO" + r"\b", text, re.IGNORECASE):
                violations.append(f"{path.relative_to(ROOT)} contains unfinished marker")
            if path.suffix == ".py":
                check_python_ast(path, violations)
            if "src/private_ai_terminal/web" in path.as_posix():
                lowered_web = text.lower()
                forbidden_web_terms = {"sqlite", "database_path", "context_badge_summary =", "fake token"}
                for term in forbidden_web_terms:
                    if term in lowered_web:
                        violations.append(f"{path.relative_to(ROOT)} web layer mentions forbidden term {term}")
                if '"/api/' not in text and "'/api/" not in text and "`/api/" not in text and path.suffix == ".js":
                    violations.append(f"{path.relative_to(ROOT)} does not call backend API routes")
            if path.is_relative_to(ROOT / "src" / "private_ai_terminal"):
                lowered = text.lower()
                for word in PROTECTED_DB_WORDS:
                    if word in lowered:
                        violations.append(f"{path.relative_to(ROOT)} mentions protected future table {word}")
    if violations:
        print("Static check failed:")
        for violation in violations:
            print(f"- {violation}")
        return 1
    print("Static check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
