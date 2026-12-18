"""Settings, read from environment variables so tests can point at their own database.

BUGTRACKER_DB       path of the SQLite database file   (default: bugs.db)
BUGTRACKER_API_KEY  key required by every write request (default: dev-key-123)
"""
import os


def db_path() -> str:
    return os.getenv("BUGTRACKER_DB", "bugs.db")


def api_key() -> str:
    return os.getenv("BUGTRACKER_API_KEY", "dev-key-123")
