"""SQLite Unit of Work and repository boundary."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import TracebackType

from private_ai_terminal.db.connection import close_quietly, connect_sqlite, immediate_transaction
from private_ai_terminal.repositories.audit_repository import AuditRepository
from private_ai_terminal.repositories.artifact_repository import (
    ArtifactRepository,
    FileRepository,
    RetentionReviewRepository,
    PurgeTransactionRepository,
)
from private_ai_terminal.repositories.alive_memory_repository import AliveMemoryRepository
from private_ai_terminal.repositories.memory_recall_repository import MemoryRecallRepository
from private_ai_terminal.repositories.backup_repository import BackupRepository
from private_ai_terminal.repositories.api_key_repository import ApiKeyRefRepository, ProviderInvocationRecordRepository
from private_ai_terminal.repositories.context_repository import ContextBuildRepository
from private_ai_terminal.repositories.conversation_repository import ConversationRepository
from private_ai_terminal.repositories.core_ai_invocation_repository import (
    CoreAIInvocationRepository,
    ThirdPersonSummarySlotRepository,
)
from private_ai_terminal.repositories.external_api_config_repository import (
    ExternalApiConfigRepository,
    ExternalModelOutputRepository,
)
from private_ai_terminal.repositories.cli_repository import (
    CliChangeFileRepository,
    CliChangeSetRepository,
    CliEventRepository,
    CliRunRepository,
    CliSessionRepository,
)
from private_ai_terminal.repositories.cli_orchestrator_repository import CliOrchestratorTaskRepository
from private_ai_terminal.repositories.cli_readiness_repository import CliRuntimeReadinessRepository
from private_ai_terminal.repositories.capability_repository import (
    CapabilityContextResultRepository,
    CapabilityInvocationRepository,
    CapabilityRepository,
    CapabilitySnapshotRepository,
    SpaceCapabilityBindingRepository,
    TurnCapabilitySelectionRepository,
)
from private_ai_terminal.repositories.compression_config_repository import (
    CompressionConfigRepository,
    CompressionTaskRepository,
)
from private_ai_terminal.repositories.log_repository import LogRepository
from private_ai_terminal.repositories.memory_repository import MemoryRepository
from private_ai_terminal.repositories.public_memory_repository import PublicMemoryRepository
from private_ai_terminal.repositories.pending_change_repository import (
    PendingActionItemRepository,
    PendingChangeRepository,
    PendingExecutionReviewRepository,
    PendingExternalExecutionRepository,
    PermissionConfirmationItemRepository,
    PermissionConfirmationRepository,
    WriteCommandReceiptRepository,
)
from private_ai_terminal.repositories.policy_repository import PolicyDecisionRepository
from private_ai_terminal.repositories.model_instance_repository import (
    CoreAIIdentityRepository,
    ModelInstanceRepository,
)
from private_ai_terminal.repositories.prompt_repository import PromptRepository
from private_ai_terminal.repositories.project_workspace_repository import (
    CanvasStateRepository,
    CanvasTabRepository,
    ProjectConversationLinkRepository,
    ProjectFileRepository,
    ProjectRepository,
)
from private_ai_terminal.repositories.python_sandbox_repository import (
    PythonSandboxFileRepository,
    PythonSandboxJobRepository,
)
from private_ai_terminal.repositories.search_repository import (
    SearchEvidenceItemRepository,
    SearchRunRepository,
    SearchToolConfigRepository,
)
from private_ai_terminal.repositories.media_repository import (
    MediaAssetRepository,
    MediaTaskRepository,
    MediaToolConfigRepository,
)
from private_ai_terminal.repositories.mcp_repository import (
    MCPConfigImportRepository,
    MCPDiagnosticRepository,
    MCPServerRepository,
    MCPServerToolRepository,
    MCPToolInvocationRepository,
)
from private_ai_terminal.repositories.provider_role_repository import (
    ModelRoleAssignmentRepository,
    ModelRoleSlotRepository,
    ProviderConfigRepository,
    ProviderGroupRepository,
)
from private_ai_terminal.repositories.private_notebook_repository import PrivateNotebookRepository
from private_ai_terminal.repositories.notebook_access_repository import NotebookAccessRepository
from private_ai_terminal.repositories.reference_bridge_repository import ReferenceBridgeRepository
from private_ai_terminal.repositories.reference_bridge_package_repository import ReferenceBridgePackageRepository
from private_ai_terminal.repositories.settings_repository import SettingsRepository
from private_ai_terminal.repositories.space_repository import SpaceRepository
from private_ai_terminal.repositories.skill_repository import SkillRepository
from private_ai_terminal.repositories.worldbook_repository import WorldbookRepository


class SQLiteUnitOfWork:
    """Coordinates one explicit SQLite write transaction across repositories."""

    def __init__(self, database_path: Path, *, timeout_seconds: float = 30.0) -> None:
        self._database_path = database_path
        self._timeout_seconds = timeout_seconds
        self.connection: sqlite3.Connection | None = None
        self.settings: SettingsRepository | None = None
        self.prompts: PromptRepository | None = None
        self.logs: LogRepository | None = None
        self.audit_logs: AuditRepository | None = None
        self.policy_decisions: PolicyDecisionRepository | None = None
        self.pending_changes: PendingChangeRepository | None = None
        self.permission_confirmations: PermissionConfirmationRepository | None = None
        self.pending_action_items: PendingActionItemRepository | None = None
        self.permission_confirmation_items: PermissionConfirmationItemRepository | None = None
        self.pending_execution_reviews: PendingExecutionReviewRepository | None = None
        self.pending_external_executions: PendingExternalExecutionRepository | None = None
        self.write_command_receipts: WriteCommandReceiptRepository | None = None
        self.backups: BackupRepository | None = None
        self.files: FileRepository | None = None
        self.artifacts: ArtifactRepository | None = None
        self.retention_reviews: RetentionReviewRepository | None = None
        self.purge_transactions: PurgeTransactionRepository | None = None
        self.spaces: SpaceRepository | None = None
        self.model_instances: ModelInstanceRepository | None = None
        self.memories: MemoryRepository | None = None
        self.public_memories: PublicMemoryRepository | None = None
        self.core_ai_identities: CoreAIIdentityRepository | None = None
        self.api_key_refs: ApiKeyRefRepository | None = None
        self.provider_invocation_records: ProviderInvocationRecordRepository | None = None
        self.conversations: ConversationRepository | None = None
        self.core_ai_invocations: CoreAIInvocationRepository | None = None
        self.third_person_summary_slots: ThirdPersonSummarySlotRepository | None = None
        self.context_builds: ContextBuildRepository | None = None
        self.private_notebooks: PrivateNotebookRepository | None = None
        self.notebook_access: NotebookAccessRepository | None = None
        self.reference_bridges: ReferenceBridgeRepository | None = None
        self.reference_bridge_packages: ReferenceBridgePackageRepository | None = None
        self.external_api_configs: ExternalApiConfigRepository | None = None
        self.external_model_outputs: ExternalModelOutputRepository | None = None
        self.cli_sessions: CliSessionRepository | None = None
        self.cli_runs: CliRunRepository | None = None
        self.cli_events: CliEventRepository | None = None
        self.cli_change_sets: CliChangeSetRepository | None = None
        self.cli_change_files: CliChangeFileRepository | None = None
        self.cli_orchestrator_tasks: CliOrchestratorTaskRepository | None = None
        self.cli_runtime_readiness: CliRuntimeReadinessRepository | None = None
        self.compression_configs: CompressionConfigRepository | None = None
        self.compression_tasks: CompressionTaskRepository | None = None
        self.provider_groups: ProviderGroupRepository | None = None
        self.provider_configs: ProviderConfigRepository | None = None
        self.model_role_slots: ModelRoleSlotRepository | None = None
        self.model_role_assignments: ModelRoleAssignmentRepository | None = None
        self.projects: ProjectRepository | None = None
        self.project_conversation_links: ProjectConversationLinkRepository | None = None
        self.project_files: ProjectFileRepository | None = None
        self.canvas_states: CanvasStateRepository | None = None
        self.canvas_tabs: CanvasTabRepository | None = None
        self.python_sandbox_jobs: PythonSandboxJobRepository | None = None
        self.python_sandbox_files: PythonSandboxFileRepository | None = None
        self.search_tool_configs: SearchToolConfigRepository | None = None
        self.search_runs: SearchRunRepository | None = None
        self.search_evidence_items: SearchEvidenceItemRepository | None = None
        self.media_tool_configs: MediaToolConfigRepository | None = None
        self.media_assets: MediaAssetRepository | None = None
        self.media_tasks: MediaTaskRepository | None = None
        self.alive_memory: AliveMemoryRepository | None = None
        self.memory_recall: MemoryRecallRepository | None = None
        self.mcp_servers: MCPServerRepository | None = None
        self.mcp_config_imports: MCPConfigImportRepository | None = None
        self.mcp_connection_diagnostics: MCPDiagnosticRepository | None = None
        self.mcp_server_tools: MCPServerToolRepository | None = None
        self.mcp_tool_invocations: MCPToolInvocationRepository | None = None
        self.capabilities: CapabilityRepository | None = None
        self.space_capability_bindings: SpaceCapabilityBindingRepository | None = None
        self.turn_capability_selections: TurnCapabilitySelectionRepository | None = None
        self.capability_invocations: CapabilityInvocationRepository | None = None
        self.capability_context_results: CapabilityContextResultRepository | None = None
        self.capability_snapshots: CapabilitySnapshotRepository | None = None
        self.skills: SkillRepository | None = None
        self.worldbooks: WorldbookRepository | None = None
        self._transaction = None
        self._committed = False

    def __enter__(self) -> "SQLiteUnitOfWork":
        self.connection = connect_sqlite(self._database_path, timeout_seconds=self._timeout_seconds)
        self._transaction = immediate_transaction(self.connection)
        self._transaction.__enter__()
        self.settings = SettingsRepository(self.connection)
        self.prompts = PromptRepository(self.connection)
        self.logs = LogRepository(self.connection)
        self.audit_logs = AuditRepository(self.connection)
        self.policy_decisions = PolicyDecisionRepository(self.connection)
        self.pending_changes = PendingChangeRepository(self.connection)
        self.permission_confirmations = PermissionConfirmationRepository(self.connection)
        self.pending_action_items = PendingActionItemRepository(self.connection)
        self.permission_confirmation_items = PermissionConfirmationItemRepository(self.connection)
        self.pending_execution_reviews = PendingExecutionReviewRepository(self.connection)
        self.pending_external_executions = PendingExternalExecutionRepository(self.connection)
        self.write_command_receipts = WriteCommandReceiptRepository(self.connection)
        self.backups = BackupRepository(self.connection)
        self.files = FileRepository(self.connection)
        self.artifacts = ArtifactRepository(self.connection)
        self.retention_reviews = RetentionReviewRepository(self.connection)
        self.purge_transactions = PurgeTransactionRepository(self.connection)
        self.spaces = SpaceRepository(self.connection)
        self.model_instances = ModelInstanceRepository(self.connection)
        self.memories = MemoryRepository(self.connection)
        self.public_memories = PublicMemoryRepository(self.connection)
        self.core_ai_identities = CoreAIIdentityRepository(self.connection)
        self.api_key_refs = ApiKeyRefRepository(self.connection)
        self.provider_invocation_records = ProviderInvocationRecordRepository(self.connection)
        self.conversations = ConversationRepository(self.connection)
        self.core_ai_invocations = CoreAIInvocationRepository(self.connection)
        self.third_person_summary_slots = ThirdPersonSummarySlotRepository(self.connection)
        self.context_builds = ContextBuildRepository(self.connection)
        self.private_notebooks = PrivateNotebookRepository(self.connection)
        self.notebook_access = NotebookAccessRepository(self.connection)
        self.reference_bridges = ReferenceBridgeRepository(self.connection)
        self.reference_bridge_packages = ReferenceBridgePackageRepository(self.connection)
        self.external_api_configs = ExternalApiConfigRepository(self.connection)
        self.external_model_outputs = ExternalModelOutputRepository(self.connection)
        self.cli_sessions = CliSessionRepository(self.connection)
        self.cli_runs = CliRunRepository(self.connection)
        self.cli_events = CliEventRepository(self.connection)
        self.cli_change_sets = CliChangeSetRepository(self.connection)
        self.cli_change_files = CliChangeFileRepository(self.connection)
        self.cli_orchestrator_tasks = CliOrchestratorTaskRepository(self.connection)
        self.cli_runtime_readiness = CliRuntimeReadinessRepository(self.connection)
        self.compression_configs = CompressionConfigRepository(self.connection)
        self.compression_tasks = CompressionTaskRepository(self.connection)
        self.provider_groups = ProviderGroupRepository(self.connection)
        self.provider_configs = ProviderConfigRepository(self.connection)
        self.model_role_slots = ModelRoleSlotRepository(self.connection)
        self.model_role_assignments = ModelRoleAssignmentRepository(self.connection)
        self.projects = ProjectRepository(self.connection)
        self.project_conversation_links = ProjectConversationLinkRepository(self.connection)
        self.project_files = ProjectFileRepository(self.connection)
        self.canvas_states = CanvasStateRepository(self.connection)
        self.canvas_tabs = CanvasTabRepository(self.connection)
        self.python_sandbox_jobs = PythonSandboxJobRepository(self.connection)
        self.python_sandbox_files = PythonSandboxFileRepository(self.connection)
        self.search_tool_configs = SearchToolConfigRepository(self.connection)
        self.search_runs = SearchRunRepository(self.connection)
        self.search_evidence_items = SearchEvidenceItemRepository(self.connection)
        self.media_tool_configs = MediaToolConfigRepository(self.connection)
        self.media_assets = MediaAssetRepository(self.connection)
        self.media_tasks = MediaTaskRepository(self.connection)
        self.alive_memory = AliveMemoryRepository(self.connection)
        self.memory_recall = MemoryRecallRepository(self.connection)
        self.mcp_servers = MCPServerRepository(self.connection)
        self.mcp_config_imports = MCPConfigImportRepository(self.connection)
        self.mcp_connection_diagnostics = MCPDiagnosticRepository(self.connection)
        self.mcp_server_tools = MCPServerToolRepository(self.connection)
        self.mcp_tool_invocations = MCPToolInvocationRepository(self.connection)
        self.capabilities = CapabilityRepository(self.connection)
        self.space_capability_bindings = SpaceCapabilityBindingRepository(self.connection)
        self.turn_capability_selections = TurnCapabilitySelectionRepository(self.connection)
        self.capability_invocations = CapabilityInvocationRepository(self.connection)
        self.capability_context_results = CapabilityContextResultRepository(self.connection)
        self.capability_snapshots = CapabilitySnapshotRepository(self.connection)
        self.skills = SkillRepository(self.connection)
        self.worldbooks = WorldbookRepository(self.connection)
        return self

    def commit(self) -> None:
        self._committed = True

    def rollback(self) -> None:
        self._committed = False

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        assert self.connection is not None
        assert self._transaction is not None
        missing_commit_error: RuntimeError | None = None
        if exc_type is None and not self._committed:
            missing_commit_error = RuntimeError("UnitOfWork exited without commit.")
            exc_type = RuntimeError
            exc = missing_commit_error
        try:
            self._transaction.__exit__(exc_type, exc, traceback)
        finally:
            close_quietly(self.connection)
            self.connection = None
        if missing_commit_error is not None:
            raise missing_commit_error
        return False
