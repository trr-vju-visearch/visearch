"""Owner-only Admin Stats, Latency Distribution & Index Size Comparison (/api/admin/stats)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..adapters.stats_adapter import get_admin_stats
from ..auth import AuthenticatedOwner, require_org_owner
from ..config import BackendSettings, get_settings
from ..schemas import AdminStatsResponse

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/stats", response_model=AdminStatsResponse)
def admin_stats(
    _owner: AuthenticatedOwner = Depends(require_org_owner),
    settings: BackendSettings = Depends(get_settings),
) -> AdminStatsResponse:
    return get_admin_stats(settings)
