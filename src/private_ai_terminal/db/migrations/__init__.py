"""Registered database migrations."""

from __future__ import annotations

from private_ai_terminal.db.migrations.m02_0001_base_persistence import MIGRATION as M02_0001
from private_ai_terminal.db.migrations.m03_0002_space_tree_settings_prompts import MIGRATION as M03_0002
from private_ai_terminal.db.migrations.m04_0003_model_instances_core_ai_identities import MIGRATION as M04_0003
from private_ai_terminal.db.migrations.m05_0004_provider_gateway_api_keys import MIGRATION as M05_0004
from private_ai_terminal.db.migrations.m06_0005_conversations_messages_versions import MIGRATION as M06_0005
from private_ai_terminal.db.migrations.m07_0006_audit_policy_pending_changes import MIGRATION as M07_0006
from private_ai_terminal.db.migrations.m08_0007_core_ai_invocation_isolation import MIGRATION as M08_0007
from private_ai_terminal.db.migrations.m09_0008_context_builder_records import MIGRATION as M09_0008
from private_ai_terminal.db.migrations.m11_0009_space_object_memory_cards import MIGRATION as M11_0009
from private_ai_terminal.db.migrations.m12_0010_public_core_memory import MIGRATION as M12_0010
from private_ai_terminal.db.migrations.m13_0011_private_notebooks import MIGRATION as M13_0011
from private_ai_terminal.db.migrations.m14_0012_reference_bridges import MIGRATION as M14_0012
from private_ai_terminal.db.migrations.m15_0013_external_api_scopes import MIGRATION as M15_0013
from private_ai_terminal.db.migrations.m16_0014_compression_workers import MIGRATION as M16_0014
from private_ai_terminal.db.migrations.m20_0015_backup_import_export import MIGRATION as M20_0015
from private_ai_terminal.db.migrations.m23_0016_provider_role_registry import MIGRATION as M23_0016
from private_ai_terminal.db.migrations.m25_0017_projects_files_canvas import MIGRATION as M25_0017
from private_ai_terminal.db.migrations.m26_0018_python_sandbox import MIGRATION as M26_0018
from private_ai_terminal.db.migrations.m27_0019_search_evidence import MIGRATION as M27_0019
from private_ai_terminal.db.migrations.m28_0020_media_voice import MIGRATION as M28_0020
from private_ai_terminal.db.migrations.m30_0021_alive_memory import MIGRATION as M30_0021
from private_ai_terminal.db.migrations.m29_0022_mcp_compat import MIGRATION as M29_0022

REGISTERED_MIGRATIONS = [M02_0001, M03_0002, M04_0003, M05_0004, M06_0005, M07_0006, M08_0007, M09_0008, M11_0009, M12_0010, M13_0011, M14_0012, M15_0013, M16_0014, M20_0015, M23_0016, M25_0017, M26_0018, M27_0019, M28_0020, M30_0021, M29_0022]

__all__ = ["REGISTERED_MIGRATIONS"]
