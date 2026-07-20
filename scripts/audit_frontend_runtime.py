"""Audit the frontend runtime directory for legacy collisions and fragile patterns."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "private_ai_terminal" / "web" / "static"
REPORT = ROOT / "FRONTEND_RUNTIME_AUDIT.json"

LEGACY_RUNTIME_FILES = {
    "backend_adapter_v3.js",
    "backend_adapter_full.js",
    "index.html.before-m10-hotfix-20260626-005137.bak",
    "index_v1_6_fixed_v15_updated_round4.html",
}

PATTERNS = {
    "local_storage": re.compile(r"\blocalStorage\b"),
    "mutation_observer": re.compile(r"\bMutationObserver\b"),
    "clone_node": re.compile(r"\.cloneNode\s*\("),
    "interval": re.compile(r"\bsetInterval\s*\("),
    "timeout": re.compile(r"\bsetTimeout\s*\("),
    "send_now": re.compile(r"\bsendNow(?:V\d+)?\b"),
    "fake_or_mock": re.compile(r"fake|mock|静态原型测试回复|测试回复", re.I),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def main() -> None:
    files = sorted(path for path in STATIC.glob("*") if path.is_file())
    hashes: dict[str, list[str]] = {}
    details: dict[str, dict[str, object]] = {}

    for path in files:
        content = path.read_text(encoding="utf-8", errors="replace")
        digest = sha256(path)
        hashes.setdefault(digest, []).append(path.name)

        ids = re.findall(r'\bid=["\']([^"\']+)["\']', content)
        duplicate_ids = {key: count for key, count in Counter(ids).items() if count > 1}
        details[path.name] = {
            "bytes": path.stat().st_size,
            "lines": content.count("\n") + 1,
            "inline_script_blocks": len(re.findall(r"<script(?![^>]+\bsrc=)[^>]*>", content, re.I)),
            "inline_style_blocks": len(re.findall(r"<style\b", content, re.I)),
            "duplicate_static_ids": duplicate_ids,
            "pattern_counts": {name: len(pattern.findall(content)) for name, pattern in PATTERNS.items()},
        }

    duplicate_files = [names for names in hashes.values() if len(names) > 1]
    result = {
        "static_directory": str(STATIC),
        "files": details,
        "duplicate_files": duplicate_files,
        "legacy_files_still_in_runtime": sorted(name for name in LEGACY_RUNTIME_FILES if (STATIC / name).exists()),
        "recommendations": [
            "Keep exactly one production HTML entrypoint.",
            "Move all state from localStorage to an explicit store backed by APIs where persistence is required.",
            "Split the 238KB inline legacy script into feature modules; do not add more runtime patches.",
            "Each UI action must have a single event owner.",
            "CTX must render from the historical context_build_record_id, not a reconstructed current snapshot.",
        ],
    }
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(REPORT)


if __name__ == "__main__":
    main()
