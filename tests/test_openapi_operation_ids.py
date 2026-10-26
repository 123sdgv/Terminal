"""Regression tests for stable and unique OpenAPI operation IDs."""

from __future__ import annotations

from collections import Counter

from private_ai_terminal.api.app import create_app


def test_openapi_operation_ids_are_unique() -> None:
    schema = create_app().openapi()

    operation_ids = [
        operation["operationId"]
        for path_item in schema["paths"].values()
        for method, operation in path_item.items()
        if method.lower() in {"get", "post", "put", "patch", "delete", "options", "head"}
        and isinstance(operation, dict)
        and "operationId" in operation
    ]

    duplicates = sorted(
        operation_id
        for operation_id, count in Counter(operation_ids).items()
        if count > 1
    )

    assert duplicates == []


def test_core_ai_identity_registry_has_stable_operation_id() -> None:
    schema = create_app().openapi()

    operation = schema["paths"]["/api/core-ai-identities"]["get"]

    assert operation["operationId"] == "list_registered_core_ai_identities"
