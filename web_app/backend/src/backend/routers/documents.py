"""Owner-only Document Management endpoints (/api/documents)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Path, Query, UploadFile

from ..adapters.document_adapter import (
    delete_document_by_id,
    list_documents_paginated,
    upload_and_index_document,
)
from ..auth import AuthenticatedOwner, require_org_owner
from ..config import BackendSettings, get_settings
from ..schemas import (
    DocumentDeleteResponse,
    DocumentUploadResponse,
    PaginatedDocumentsResponse,
)

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.get("", response_model=PaginatedDocumentsResponse)
def get_documents(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    status: Literal["active", "deleted"] | None = Query(default=None),
    _owner: AuthenticatedOwner = Depends(require_org_owner),
    settings: BackendSettings = Depends(get_settings),
) -> PaginatedDocumentsResponse:
    return list_documents_paginated(
        settings, page=page, page_size=page_size, status_filter=status
    )


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    _owner: AuthenticatedOwner = Depends(require_org_owner),
    settings: BackendSettings = Depends(get_settings),
) -> DocumentUploadResponse:
    return await upload_and_index_document(file, title, settings)


@router.delete("/{doc_id}", response_model=DocumentDeleteResponse)
def delete_document(
    doc_id: int = Path(..., ge=0),
    _owner: AuthenticatedOwner = Depends(require_org_owner),
    settings: BackendSettings = Depends(get_settings),
) -> DocumentDeleteResponse:
    return delete_document_by_id(doc_id, settings)
