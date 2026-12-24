"""Public Search & Query AST Explanation endpoints (/api/search)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from ..adapters.search_adapter import execute_search_request
from ..config import BackendSettings, get_settings
from ..schemas import SearchRequestModel, SearchResponseModel

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search", response_model=SearchResponseModel)
def search_get(
    q: str = Query(default="", description="Search query string"),
    mode: Literal["boolean", "bm25", "tfidf"] = Query(default="bm25"),
    top_k: int = Query(default=10, ge=1, le=100),
    fuzzy: bool = Query(default=True),
    fuzzy_max_dist: Literal[1, 2] = Query(default=2),
    accent_insensitive: bool = Query(default=False),
    settings: BackendSettings = Depends(get_settings),
) -> JSONResponse:
    req = SearchRequestModel(
        query=q,
        mode=mode,
        top_k=top_k,
        fuzzy=fuzzy,
        fuzzy_max_dist=fuzzy_max_dist,
        accent_insensitive=accent_insensitive,
    )
    status_code, payload = execute_search_request(req, settings)
    return JSONResponse(status_code=status_code, content=payload.model_dump())


@router.post("/search", response_model=SearchResponseModel)
def search_post(
    req: SearchRequestModel,
    settings: BackendSettings = Depends(get_settings),
) -> JSONResponse:
    status_code, payload = execute_search_request(req, settings)
    return JSONResponse(status_code=status_code, content=payload.model_dump())
