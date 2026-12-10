import atexit
import os
import tempfile
from pathlib import Path

_TEMP_ROOT = tempfile.TemporaryDirectory(prefix="claimpilot-tests-")
TEST_ROOT = Path(_TEMP_ROOT.name)


def configure_test_database() -> None:
    database_path = TEST_ROOT / "claimpilot_test.sqlite"
    os.environ["APP_ENV"] = "development"
    os.environ["AUTH_SECRET"] = "claimpilot-tests-only-secret-not-for-production"
    os.environ["ALLOW_DEMO_HEADER"] = "false"
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"
    os.environ["CORS_ORIGINS"] = "http://localhost:5173"
    os.environ["STORAGE_BACKEND"] = "local"
    os.environ["SUPABASE_URL"] = ""
    os.environ["SUPABASE_SERVICE_KEY"] = ""
    os.environ["MALWARE_SCANNER_HOST"] = ""


def test_artifact_directory(name: str) -> Path:
    directory = TEST_ROOT / name
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _cleanup_test_root() -> None:
    try:
        from app.db import engine

        engine.dispose()
    except (ImportError, RuntimeError):
        pass
    _TEMP_ROOT.cleanup()


atexit.register(_cleanup_test_root)
