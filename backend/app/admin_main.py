"""
Retired duplicate FastAPI application entrypoint.
Re-exports the unified enterprise application from backend.app.main so any legacy
scripts or tests importing backend.app.admin_main continue working without duplicate routes.
"""
from backend.app.main import app, ADMIN_PASSWORD  # noqa: F401
