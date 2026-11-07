"""Compatibility entrypoint for uvicorn.

Runtime code now lives under src/ to keep the project root clean.
"""
from src.api.app import app

__all__ = ["app"]
