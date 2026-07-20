from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HANDOFFS = ROOT / "docs" / "session_handoffs"

CANONICAL_FILENAMES = {
    "M00": "M00_架构冻结与验收矩阵.md",
    "M01": "M01_仓库与本地运行骨架.md",
    "M02": "M02_数据库、迁移与持久化基础.md",
    "M03": "M03_Space树、设置与Prompt版本.md",
    "M04": "M04_模型实例与核心AI身份绑定.md",
    "M07": "M07_审计日志权限与待确认变更.md",
    "M08": "M08_核心AI调用与主线隔离.md",
    "M09": "M09_ContextBuilder与不可变上下文记录.md",
    "M10": "M10_TerminalShell统一聊天UI与ContextBadge.md",
    "M11": "M11_SpaceObject记忆卡.md",
    "M12": "M12_PublicCore长期记忆.md",
    "M13": "M13_核心AI私人Notebook.md",
}

HEADING_RE = re.compile(r"^#\s*(M\d{2})")


def module_id_from_file(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
    first_line = text.splitlines()[0] if text.splitlines() else ""
    match = HEADING_RE.match(first_line)
    if not match:
        return None
    return match.group(1)


def main() -> int:
    if not HANDOFFS.exists():
        raise SystemExit(f"missing directory: {HANDOFFS}")

    grouped: dict[str, list[Path]] = {}
    for path in HANDOFFS.glob("*.md"):
        if path.name == "TEMPLATE.md":
            continue
        module_id = module_id_from_file(path)
        if module_id:
            grouped.setdefault(module_id, []).append(path)

    created_or_rewritten: list[str] = []
    deleted: list[str] = []

    for module_id, paths in sorted(grouped.items()):
        canonical_name = CANONICAL_FILENAMES.get(module_id)
        if not canonical_name:
            continue
        canonical_path = HANDOFFS / canonical_name

        source_path = next((p for p in paths if p.name == canonical_name), paths[0])
        source_text = source_path.read_text(encoding="utf-8")
        canonical_path.write_text(source_text, encoding="utf-8")
        created_or_rewritten.append(canonical_name)

    for path in list(HANDOFFS.glob("*.md")):
        if path.name == "TEMPLATE.md":
            continue
        module_id = module_id_from_file(path)
        canonical_name = CANONICAL_FILENAMES.get(module_id or "")
        if canonical_name and path.name != canonical_name:
            deleted.append(path.name)
            path.unlink()

    print("created_or_rewritten:")
    for name in created_or_rewritten:
        print(f"  {name}")

    print("deleted_duplicates:")
    for name in deleted:
        print(f"  {name}")

    print("remaining:")
    for path in sorted(HANDOFFS.glob("*.md"), key=lambda p: p.name):
        print(f"  {path.name}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
