"""ViSearch FastAPI Backend package."""

from __future__ import annotations

import uvicorn

from .app import app, create_app

__all__ = ["app", "create_app", "main"]


def main() -> None:
    uvicorn.run("backend.app:app", host="0.0.0.0", port=8000, reload=False)
