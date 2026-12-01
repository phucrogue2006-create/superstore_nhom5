"""Configuration settings for Superstore Nhom 5 Cloud & Local Web Application."""

import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_writable_dir(env_key: str, default_subdir: str) -> Path:
    custom = os.environ.get(env_key)
    candidate = Path(custom) if custom else (BASE_DIR / default_subdir)
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        probe = candidate / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return candidate
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "superstore_nhom5" / default_subdir
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


DATA_DIR = _resolve_writable_dir("DATA_DIR", "data")
BACKUP_DIR = _resolve_writable_dir("BACKUP_DIR", "backups")
SQL_DIR = BASE_DIR / "sql"
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

# Backend mode: 'sqlite' (auto-seeded from 01/02/03 SQL, cloud-ready WAL mode) or 'mssql' (SQL Server via pyodbc)
DB_BACKEND = os.environ.get("DB_BACKEND", "sqlite").lower()
SQLITE_PATH = Path(os.environ.get("SQLITE_PATH", str(DATA_DIR / "superstore_nhom5.db")))

# SQL Server connection parameters (used when DB_BACKEND=mssql)
MSSQL_CONN_STR = os.environ.get("MSSQL_CONN_STR", "")
MSSQL_DRIVER = os.environ.get("MSSQL_DRIVER", "ODBC Driver 17 for SQL Server")
MSSQL_SERVER = os.environ.get("MSSQL_SERVER", "localhost")
MSSQL_DATABASE = os.environ.get("MSSQL_DATABASE", "Superstore_Nhom5")
MSSQL_USER = os.environ.get("MSSQL_USER", "")
MSSQL_PASSWORD = os.environ.get("MSSQL_PASSWORD", "")
MSSQL_TRUSTED = os.environ.get("MSSQL_TRUSTED", "yes")

# Cloud platforms (Render, Railway, Fly.io) inject PORT; bind 0.0.0.0 automatically when PORT is set
_cloud_port = os.environ.get("PORT")
HOST = os.environ.get("HOST", os.environ.get("APP_HOST", "0.0.0.0" if _cloud_port else "127.0.0.1"))
PORT = int(_cloud_port or os.environ.get("APP_PORT", "8000"))
SECRET_KEY = os.environ.get("APP_SECRET", "superstore-nhom5-cloud-edition-2026")
SESSION_TTL_SECONDS = 12 * 3600
APP_VERSION = "2.0 Cloud"
