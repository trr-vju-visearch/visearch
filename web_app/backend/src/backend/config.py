"""Environment-driven settings for the ViSearch FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_WEB_APP_ROOT = _BACKEND_ROOT.parent
_REPO_ROOT = _BACKEND_ROOT.parents[1] if len(_BACKEND_ROOT.parents) > 1 else _BACKEND_ROOT


def has_engine_modules(path: Path) -> bool:
    """Return True only when real TV1+TV2+TV3 Python modules exist (ignoring stub README dirs)."""
    return (
        (path / "core_index" / "index_core.py").is_file()
        and (path / "query_engine" / "service.py").is_file()
        and (path / "vn_ranker" / "service.py").is_file()
    )


def _read_dotenv_fallbacks() -> dict[str, str]:
    """Read key=value fallbacks from local .env files without overriding os.environ."""
    merged: dict[str, str] = {}
    # Precedence (lowest to highest): frontend/.env -> web_app/.env -> backend/.env
    for env_file in (
        _WEB_APP_ROOT / "frontend" / ".env",
        _WEB_APP_ROOT / ".env",
        _BACKEND_ROOT / ".env",
    ):
        if not env_file.is_file():
            continue
        try:
            for raw_line in env_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                k = key.strip()
                v = val.strip().strip("\"'").strip()
                if not k:
                    continue
                # Resolve relative VISEARCH_ENGINE_PATH against the directory of the .env file that declared it
                if k == "VISEARCH_ENGINE_PATH" and v and not Path(v).is_absolute():
                    v = str((env_file.parent / v).resolve())
                merged[k] = v
        except OSError:
            continue
    return merged


def _default_engine_path(dotenv_vals: dict[str, str] | None = None) -> Path:
    env_val = os.getenv("VISEARCH_ENGINE_PATH")
    if env_val:
        raw_path = Path(env_val)
        resolved = (_BACKEND_ROOT / raw_path).resolve() if not raw_path.is_absolute() else raw_path
        if has_engine_modules(resolved):
            return resolved
        if has_engine_modules(raw_path):
            return raw_path
        # If VISEARCH_ENGINE_PATH pointed to the unified repo root (`../..`) on a split branch
        # where core_index/ only has skeleton READMEs, fall through to sibling `visearch-dev` if present.
        sibling_dev = _REPO_ROOT.parent / "visearch-dev"
        try:
            points_to_skeleton_root = resolved.resolve() == _REPO_ROOT.resolve()
        except OSError:
            points_to_skeleton_root = False
        if points_to_skeleton_root and has_engine_modules(sibling_dev):
            return sibling_dev
        return raw_path

    if dotenv_vals and dotenv_vals.get("VISEARCH_ENGINE_PATH"):
        dotenv_engine = Path(dotenv_vals["VISEARCH_ENGINE_PATH"])
        if has_engine_modules(dotenv_engine):
            return dotenv_engine

    for candidate in (
        Path("/opt/visearch-engine"),
        _REPO_ROOT,
        _REPO_ROOT.parent / "visearch-dev",
    ):
        if has_engine_modules(candidate):
            return candidate

    return _REPO_ROOT


@dataclass(slots=True)
class BackendSettings:
    data_dir: Path
    db_filename: str
    uploads_dir: Path
    index_dir: Path
    engine_path: Path
    better_auth_secret: str
    github_org_name: str
    cors_origins: list[str]
    max_upload_bytes: int = 32 * 1024 * 1024  # 32 MiB

    @property
    def db_path(self) -> Path:
        return self.data_dir / self.db_filename


def get_settings() -> BackendSettings:
    default_shared = _REPO_ROOT / "shared"
    dotenv_vals = _read_dotenv_fallbacks()

    def _cfg(key: str, default: str = "") -> str:
        env_v = os.getenv(key)
        if env_v is not None:
            return env_v
        return dotenv_vals.get(key, default)

    data_dir = Path(_cfg("VISEARCH_DATA_DIR", str(default_shared / "sqlite")))
    db_filename = _cfg("VISEARCH_DB_FILENAME", "visearch.db")
    uploads_dir = Path(_cfg("VISEARCH_UPLOADS_DIR", str(default_shared / "uploads")))
    index_dir = Path(_cfg("VISEARCH_INDEX_DIR", str(default_shared / "index_state")))
    engine_path = _default_engine_path(dotenv_vals)
    better_auth_secret = _cfg("BETTER_AUTH_SECRET", "").strip().strip("\"'").strip()
    github_org_name = _cfg("GITHUB_ORG_NAME", "trr-vju-visearch").strip()
    raw_cors = _cfg("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000")
    cors_origins = [origin.strip() for origin in raw_cors.split(",") if origin.strip()]
    return BackendSettings(
        data_dir=data_dir,
        db_filename=db_filename,
        uploads_dir=uploads_dir,
        index_dir=index_dir,
        engine_path=engine_path,
        better_auth_secret=better_auth_secret,
        github_org_name=github_org_name,
        cors_origins=cors_origins,
    )
