"""FastAPI + WebSocket web server and Vanilla ES HTML5 frontend for PyPSI."""

from .app import app, create_app

__all__ = ["app", "create_app"]
