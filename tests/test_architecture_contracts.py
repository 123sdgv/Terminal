from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARCH = ROOT / "docs" / "architecture"
MANIFEST = json.loads((ARCH / "contract_manifest.json").read_text(encoding="utf-8"))

# Local developer/runtime artifacts are not project implementation files.
# Keep contract scans focused on the delivered source tree so a normal
# in-project virtual environment does not create false failures.
IGNORED_DIR_NAMES = {
    ".venv",
    ".venv-linux",
    "venv",
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}


def is_ignored_path(path: Path) -> bool:
    relative_parts = path.relative_to(ROOT).parts
    return any(part in IGNORED_DIR_NAMES for part in relative_parts)


def iter_project_files():
    for path in ROOT.rglob("*"):
        if path.is_file() and not is_ignored_path(path):
            yield path


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


class ArchitectureContractTests(unittest.TestCase):
    def test_required_deliverables_exist(self) -> None:
        required = [
            "docs/architecture/terminology.md",
            "docs/architecture/domain_model.md",
            "docs/architecture/permission_matrix.md",
            "docs/architecture/state_machines.md",
            "docs/architecture/global_invariants.md",
            "docs/architecture/mvp_scope.md",
            "docs/architecture/error_and_audit_conventions.md",
            "docs/architecture/acceptance_matrix.md",
            "docs/architecture/contract_manifest.json",
            "docs/adr/0001-explicit-identity-binding-and-kernel-boundaries.md",
            "docs/adr/TEMPLATE.md",
            "docs/project_state.md",
            "docs/module_registry.md",
            "docs/session_handoffs/TEMPLATE.md",
            "docs/session_handoffs/M00_架构冻结与验收矩阵.md",
        ]
        missing = [path for path in required if not (ROOT / path).is_file()]
        self.assertEqual([], missing, f"missing deliverables: {missing}")

    def test_required_terms_present(self) -> None:
        text = read("docs/architecture/terminology.md")
        for term in MANIFEST["required_terms"]:
            with self.subTest(term=term):
                self.assertIn(term, text)
        self.assertIn("gemini", text)
        self.assertIn("gpt", text)
        self.assertIn("claude", text)
        self.assertIn("grok", text)

    def test_identity_is_explicit_not_name_based(self) -> None:
        text = "\n".join(
            [
                read("docs/architecture/terminology.md"),
                read("docs/architecture/global_invariants.md"),
                read("docs/adr/0001-explicit-identity-binding-and-kernel-boundaries.md"),
            ]
        )
        for field in MANIFEST["forbidden_identity_inference"]:
            with self.subTest(field=field):
                self.assertIn(field, text)
        self.assertIn("不得作为身份", text)
        self.assertIn("显式绑定", text)
        self.assertEqual(["gemini", "gpt", "claude", "grok"], MANIFEST["core_ai_types"])

    def test_all_state_machines_present(self) -> None:
        text = read("docs/architecture/state_machines.md")
        expected_markers = {
            "message_version": "Message Version 状态机",
            "conversation_branch": "Conversation Branch 状态机",
            "memory_card": "Memory Card 状态机",
            "pending_change": "Pending Change 状态机",
            "reference_bridge": "Reference Bridge 生命周期",
            "model_instance": "Model Instance 启停状态机",
            "core_ai_binding_switch": "Core AI Binding 切换状态机",
        }
        self.assertEqual(set(expected_markers), set(MANIFEST["state_machines"]))
        for marker in expected_markers.values():
            with self.subTest(marker=marker):
                self.assertIn(marker, text)
        self.assertIn("失败必须回滚到 A", text)
        self.assertIn("不得更新旧版本内容", text)

    def test_external_models_are_denied_core_memory_and_notebooks(self) -> None:
        text = read("docs/architecture/permission_matrix.md")
        public_row = next(line for line in text.splitlines() if line.startswith("| Public Core Long-term Memory"))
        own_notebook_row = next(line for line in text.splitlines() if line.startswith("| 自己的 Private Notebook"))
        other_notebook_row = next(line for line in text.splitlines() if line.startswith("| 其他 Core AI Private Notebook"))
        for row in (public_row, own_notebook_row, other_notebook_row):
            cells = [cell.strip() for cell in row.strip("|").split("|")]
            # Resource, User, Current Core, Other Core, External, Compression, Tool, Runtime, Log
            self.assertEqual("D", cells[4], row)
            self.assertEqual("D", cells[5], row)
        self.assertIn("永远 D", text)
        self.assertIn("Compression Worker", text)

    def test_formal_writes_use_pending_change(self) -> None:
        matrix = read("docs/architecture/permission_matrix.md")
        states = read("docs/architecture/state_machines.md")
        domain = read("docs/architecture/domain_model.md")
        combined = "\n".join([matrix, states, domain])
        self.assertIn("所有正式写入的统一闸门", read("docs/architecture/terminology.md"))
        self.assertIn("PendingChangeService.apply", domain)
        self.assertIn("approved -> applying", states)
        self.assertIn("直接写数据库", matrix)
        self.assertIn("D；仅仓储层可执行", matrix)
        self.assertGreaterEqual(combined.count("Pending Change"), 4)
        self.assertIn("批准前不得修改正式目标", domain)

    def test_domain_services_and_no_ui_db_bypass(self) -> None:
        text = read("docs/architecture/domain_model.md")
        services = [
            "IdentityRegistryService",
            "PermissionService",
            "SpaceService",
            "ConversationService",
            "MemoryService",
            "NotebookService",
            "ReferenceBridgeService",
            "ContextBuilderService",
            "PendingChangeService",
            "AuditService",
            "SecretReferenceService",
            "ModelInvocationGateway",
        ]
        for service in services:
            with self.subTest(service=service):
                self.assertIn(service, text)
        self.assertIn("Room 或 UI 直接查询记忆/Notebook/密钥", text)
        self.assertIn("架构违规", text)
        self.assertIn("erDiagram", text)

    def test_error_code_pattern_and_examples(self) -> None:
        pattern = re.compile(MANIFEST["error_code_pattern"])
        text = read("docs/architecture/error_and_audit_conventions.md")
        codes = sorted(set(re.findall(r"PTA-[A-Z_]+-[0-9]{4}", text)))
        self.assertGreaterEqual(len(codes), 10)
        for code in codes:
            with self.subTest(code=code):
                self.assertRegex(code, pattern)

    def test_audit_rules_and_names(self) -> None:
        pattern = re.compile(MANIFEST["audit_event_pattern"])
        text = read("docs/architecture/error_and_audit_conventions.md")
        events = sorted(set(re.findall(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.v[1-9][0-9]*", text)))
        self.assertGreaterEqual(len(events), 8)
        for event in events:
            with self.subTest(event=event):
                self.assertRegex(event, pattern)
        self.assertIn("allow/confirm/deny", read("docs/architecture/permission_matrix.md"))
        self.assertIn("不得“业务成功但无日志”", text)

    def test_scope_tiers_and_exclusions(self) -> None:
        text = read("docs/architecture/mvp_scope.md")
        for heading in ["## 1. MVP", "## 2. 第一版完整", "## 3. 后期范围", "## 4. 明确排除"]:
            with self.subTest(heading=heading):
                self.assertIn(heading, text)
        for excluded in ["自动付款", "大规模自主 Agent", "云同步", "MCP", "外接模型长期人格"]:
            with self.subTest(excluded=excluded):
                self.assertIn(excluded, text)
        self.assertEqual(["mvp", "first_complete", "later"], MANIFEST["scope_tiers"])

    def test_all_57_invariants_are_mapped(self) -> None:
        text = read("docs/architecture/global_invariants.md")
        invariant_rows = [
            line for line in text.splitlines()
            if re.match(r"^\| INV-[0-9]{3} [^|]+ \| [0-9]+ \|", line)
        ]
        ids = [re.match(r"^\| (INV-[0-9]{3}) ", line).group(1) for line in invariant_rows]
        expected = [f"INV-{number:03d}" for number in range(1, 58)]
        self.assertEqual(expected, ids)
        self.assertEqual(expected, MANIFEST["invariants"])
        rules = [int(re.search(r"\| ([0-9]+) \|", line).group(1)) for line in invariant_rows]
        self.assertEqual(list(range(1, 58)), rules)

    def test_global_regression_a_to_i_present(self) -> None:
        text = read("docs/architecture/global_invariants.md")
        for letter in "ABCDEFGHI":
            with self.subTest(letter=letter):
                self.assertRegex(text, rf"\| {letter}\. ")

    def test_templates_and_adr_present(self) -> None:
        adr = read("docs/adr/0001-explicit-identity-binding-and-kernel-boundaries.md")
        template = read("docs/adr/TEMPLATE.md")
        for heading in ["## 背景", "## 决策", "## 结果", "## 被拒绝方案", "## 测试与验收"]:
            with self.subTest(heading=heading):
                self.assertIn(heading, template)
        self.assertIn("状态：Accepted", adr)
        self.assertIn("显式模型身份绑定", adr)

    def test_templates_and_handoff_present(self) -> None:
        template = read("docs/session_handoffs/TEMPLATE.md")
        handoff = read("docs/session_handoffs/M00_架构冻结与验收矩阵.md")
        required_headings = [
            "## 1. 完成项",
            "## 2. 未完成项",
            "## 3. 文件变更",
            "## 4. 数据库迁移",
            "## 5. 接口与数据契约",
            "## 6. 测试命令与真实结果",
            "## 7. 已知风险",
            "## 8. 下一模块可依赖内容",
            "## 9. 下一模块禁止假设的内容",
            "## 10. 冲突与保守处理",
        ]
        for heading in required_headings:
            with self.subTest(heading=heading):
                self.assertIn(heading, template)
                self.assertIn(heading, handoff)


    def test_session_handoff_filenames_are_canonical(self) -> None:
        handoffs = ROOT / "docs" / "session_handoffs"
        canonical = {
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
        seen = {}
        heading_re = re.compile(r"^#\s*(M\d{2})")
        for path in handoffs.glob("*.md"):
            if path.name == "TEMPLATE.md":
                continue
            first_line = path.read_text(encoding="utf-8").splitlines()[0]
            match = heading_re.match(first_line)
            if not match:
                continue
            module_id = match.group(1)
            if module_id in canonical:
                with self.subTest(module_id=module_id, filename=path.name):
                    self.assertEqual(canonical[module_id], path.name)
                seen.setdefault(module_id, []).append(path.name)
        self.assertEqual(sorted(canonical), sorted(seen))
        duplicates = {module_id: names for module_id, names in seen.items() if len(names) != 1}
        self.assertEqual({}, duplicates)

    def test_project_tracking_docs_present(self) -> None:
        state = read("docs/project_state.md")
        registry = read("docs/module_registry.md")
        self.assertIn("M00｜架构冻结与验收矩阵", state)
        self.assertIn("M01｜仓库与本地运行骨架", state)
        self.assertIn("N/A-M00-DOCS-ONLY", state)
        self.assertIn("N/A-M01-RUNTIME-SKELETON", state)
        self.assertIn("20260625_0001_m02_base_persistence", state)
        self.assertIn("| M00 |", registry)
        self.assertIn("| M01 |", registry)
        self.assertIn("| M02 |", registry)
        self.assertIn("不可假设真实 AI 调用、记忆检索、Notebook 或 Context Builder 已实现", registry)

    def test_runtime_does_not_implement_still_forbidden_business_features(self) -> None:
        forbidden_dirs = ["alembic"]
        present = [name for name in forbidden_dirs if (ROOT / name).exists()]
        self.assertEqual([], present)
        source_files = sorted((ROOT / "src").rglob("*.py"))
        self.assertTrue(source_files, "runtime source files must exist")
        source_text = "\n".join(path.read_text(encoding="utf-8") for path in source_files)
        forbidden_runtime_markers = [
            "def invoke_model",
            "requests.",
            "httpx.",
        ]
        for marker in forbidden_runtime_markers:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, source_text)
        self.assertEqual("20260801_0039_v42_worldbook_contracts", MANIFEST["database_migration"])

    def test_no_forbidden_implementation_placeholders(self) -> None:
        forbidden = [re.compile(r"\bTODO\b", re.IGNORECASE), re.compile(r"^\s*pass\s*$", re.MULTILINE)]
        candidates = [
            path
            for path in iter_project_files()
            if path.suffix in {".md", ".json"} and path.name != "TEMPLATE.md"
        ]
        violations: list[str] = []
        for path in candidates:
            text = path.read_text(encoding="utf-8")
            for pattern in forbidden:
                if pattern.search(text):
                    violations.append(f"{path.relative_to(ROOT)}:{pattern.pattern}")
        self.assertEqual([], violations)

    def test_no_secret_like_values(self) -> None:
        patterns = [
            re.compile(r"sk-[A-Za-z0-9]{20,}"),
            re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}", re.IGNORECASE),
            re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
            re.compile(r"(?i)(?:api[_-]?key|secret)\s*[:=]\s*['\"][^'\"]{16,}['\"]"),
        ]
        violations: list[str] = []
        for path in iter_project_files():
            if path.suffix not in {".md", ".json", ".py"}:
                continue
            text = path.read_text(encoding="utf-8")
            for pattern in patterns:
                if pattern.search(text):
                    violations.append(f"{path.relative_to(ROOT)}:{pattern.pattern}")
        self.assertEqual([], violations)

    def test_manifest_forbidden_paths_are_complete(self) -> None:
        self.assertEqual(
            [
                "public_core_long_term_memory",
                "any_core_ai_private_notebook",
                "other_space_unbridged",
                "other_model_raw_chat",
                "global_log",
            ],
            MANIFEST["forbidden_external_reads"],
        )
        self.assertEqual("pending_change", MANIFEST["required_write_gate"])
        self.assertEqual("immutable_context_build_record", MANIFEST["required_context_record"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
