"""Static repository safety checks."""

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
WEB_ROOT = Path("src/private_ai_terminal/web/static")
WEB_API_MODULE = WEB_ROOT / "modules/api.js"
WEB_ENTRY_MODULE = WEB_ROOT / "app.js"
DIRECT_NETWORK_PATTERNS = (
    re.compile(r"\bfetch\s*\("),
    re.compile(r"\bXMLHttpRequest\b"),
    re.compile(r"\bWebSocket\s*\("),
)


def iter_files(root: Path = ROOT) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative_parts = path.relative_to(root).parts
        if any(part in IGNORED_PARTS for part in relative_parts):
            continue
        files.append(path)
    return files


def _parent_map(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}


def check_python_ast(path: Path, violations: list[str], *, root: Path = ROOT) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)
    relative = path.relative_to(root).as_posix()
    for node in ast.walk(tree):
        if isinstance(node, ast.Pass) and not isinstance(parents.get(node), ast.ExceptHandler):
            violations.append(f"{relative} contains pass statement outside an exception cleanup handler")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in FORBIDDEN_RUNTIME_IMPORTS:
                    violations.append(f"{relative} imports {alias.name}")
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in FORBIDDEN_RUNTIME_IMPORTS:
                violations.append(f"{relative} imports from {node.module}")


def check_web_javascript(path: Path, text: str, violations: list[str], *, root: Path = ROOT) -> None:
    relative_path = path.relative_to(root)
    relative = relative_path.as_posix()
    lowered_web = text.lower()
    forbidden_web_terms = {"sqlite", "database_path", "context_badge_summary =", "fake token"}
    for term in forbidden_web_terms:
        if term in lowered_web:
            violations.append(f"{relative} web layer mentions forbidden term {term}")

    if relative_path == WEB_API_MODULE:
        if not any(token in text for token in ('"/api/', "'/api/", "`/api/")):
            violations.append(f"{relative} does not define backend API routes")
        if not re.search(r"\bfetch\s*\(", text):
            violations.append(f"{relative} does not own the frontend fetch boundary")
        return

    for pattern in DIRECT_NETWORK_PATTERNS:
        if pattern.search(text):
            violations.append(f"{relative} bypasses the shared frontend API module")
            break

    if relative_path == WEB_ENTRY_MODULE:
        expected_import = re.compile(r'import\s*\{[^}]*\bapi\b[^}]*\}\s*from\s*["\']\./modules/api\.js["\']')
        if not expected_import.search(text):
            violations.append(f"{relative} does not import the shared frontend API module")


def check_repository(root: Path = ROOT) -> list[str]:
    violations: list[str] = []
    for path in iter_files(root):
        if path.suffix not in {".py", ".ps1", ".bat", ".cmd", ".md", ".json", ".toml", ".yml", ".yaml", ".html", ".css", ".js"} and path.name != ".env.example":
            continue
        text = path.read_text(encoding="utf-8-sig")
        relative_path = path.relative_to(root)
        relative = relative_path.as_posix()
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                violations.append(f"{relative} contains a secret-like value")
        if re.search(r"\b" + "TO" + "DO" + r"\b", text, re.IGNORECASE):
            violations.append(f"{relative} contains unfinished marker")
        if path.suffix == ".py":
            check_python_ast(path, violations, root=root)
        if path.suffix == ".js" and relative_path.is_relative_to(WEB_ROOT):
            check_web_javascript(path, text, violations, root=root)
        if path.is_relative_to(root / "src" / "private_ai_terminal"):
            lowered = text.lower()
            for word in PROTECTED_DB_WORDS:
                if word in lowered:
                    violations.append(f"{relative} mentions protected future table {word}")
    return violations


def main() -> int:
    violations = check_repository()
    if violations:
        print("Static check failed:")
        for violation in violations:
            print(f"- {violation}")
        return 1
    print("Static check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
