"""Environment-driven settings for the ViSearch FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_ROOT.parents[1] if len(_BACKEND_ROOT.parents) > 1 else _BACKEND_ROOT


def _default_engine_path() -> Path:
    env_val = os.getenv("VISEARCH_ENGINE_PATH")
    if env_val:
        return Path(env_val)
    docker_path = Path("/opt/visearch-engine")
    if docker_path.exists():
        return docker_path
    sibling_dev = _REPO_ROOT.parent / "visearch-dev"
    if sibling_dev.exists():
        return sibling_dev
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
    data_dir = Path(os.getenv("VISEARCH_DATA_DIR", str(default_shared / "sqlite")))
    db_filename = os.getenv("VISEARCH_DB_FILENAME", "visearch.db")
    uploads_dir = Path(os.getenv("VISEARCH_UPLOADS_DIR", str(default_shared / "uploads")))
    index_dir = Path(os.getenv("VISEARCH_INDEX_DIR", str(default_shared / "index_state")))
    engine_path = _default_engine_path()
    better_auth_secret = os.getenv("BETTER_AUTH_SECRET", "").strip().strip("\"'").strip()
    github_org_name = os.getenv("GITHUB_ORG_NAME", "trr-vju-visearch").strip()
    raw_cors = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000")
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
