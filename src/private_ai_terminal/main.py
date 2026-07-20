"""ASGI entry point for local uvicorn startup."""

from private_ai_terminal.api.app import create_app

app = create_app()
