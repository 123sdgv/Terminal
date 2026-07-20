"""Seed fake Core AI models for local frontend-backend integration testing.

This script is intentionally development-only. It creates one fake-provider Core AI
model for each built-in core binding when that binding has no current model.
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from private_ai_terminal.api.config import load_settings  # noqa: E402
from private_ai_terminal.services.database_service import DatabaseService  # noqa: E402
from private_ai_terminal.services.model_instance_service import ModelInstanceService  # noqa: E402

CORE_TYPES = ("gpt", "claude", "gemini", "grok")
DISPLAY = {
    "gpt": "ChatGPT Dev Fake",
    "claude": "Claude Dev Fake",
    "gemini": "Gemini Dev Fake",
    "grok": "Grok Dev Fake",
}


def main() -> None:
    settings = load_settings()
    DatabaseService(settings).upgrade()
    service = ModelInstanceService(settings)
    created = []
    skipped = []
    for core_type in CORE_TYPES:
        identity = service.get_core_ai_identity(core_type)
        if identity.get("current_model_instance_id"):
            skipped.append(core_type)
            continue
        model = service.create_model_instance(
            provider_name="fake",
            api_base_url="http://fake.local",
            upstream_model_id=f"{core_type}-fake-main",
            user_display_name=DISPLAY[core_type],
            system_identity_type="core_ai",
            core_ai_binding=core_type,
            runtime_role="main_chat",
            owner_scope_type="global",
            is_default_for_binding=True,
            metadata={"seeded_by": "scripts/seed_dev_core_models.py", "dev_only": True},
            request_id="seed-dev-core-models",
        )
        created.append(f"{core_type}:{model['id']}")
    print({"created": created, "skipped_existing": skipped, "database": str(settings.database_path)})


if __name__ == "__main__":
    main()
