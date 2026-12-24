"""Thin adapter wiring document uploads and deletions to TV3 readers, TV1 index, and SQLite."""

from __future__ import annotations

import math
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from ..config import BackendSettings
from ..db import db_session, utc_now_iso
from ..schemas import (
    DocumentDeleteResponse,
    DocumentRecordModel,
    DocumentUploadResponse,
    PaginatedDocumentsResponse,
)
from .engine_loader import get_engine_runtime

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "PDF",
    ".docx": "DOCX",
    ".txt": "TXT",
}

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _sanitize_filename(name: str) -> str:
    base = Path(name).name.strip() or "document.txt"
    return _SAFE_FILENAME_RE.sub("_", base)


def list_documents_paginated(
    settings: BackendSettings,
    *,
    page: int = 1,
    page_size: int = 10,
    status_filter: str | None = None,
) -> PaginatedDocumentsResponse:
    offset = (page - 1) * page_size
    where_clause = ""
    params: list[object] = []
    if status_filter in ("active", "deleted"):
        where_clause = "WHERE status = ?"
        params.append(status_filter)

    with db_session(settings.db_path) as conn:
        total = int(
            conn.execute(
                f"SELECT COUNT(*) AS cnt FROM documents {where_clause}", params
            ).fetchone()["cnt"]
        )
        active_cnt = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM documents WHERE status = 'active'"
            ).fetchone()["cnt"]
        )
        deleted_cnt = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM documents WHERE status = 'deleted'"
            ).fetchone()["cnt"]
        )
        rows = conn.execute(
            f"""
            SELECT doc_id, title, filename, file_type, file_size_bytes,
                   token_count, uploaded_at, deleted_at, status
            FROM documents
            {where_clause}
            ORDER BY doc_id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()

    items = [DocumentRecordModel(**dict(r)) for r in rows]
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    return PaginatedDocumentsResponse(
        items=items,
        total=total,
        active_count=active_cnt,
        deleted_count=deleted_cnt,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def upload_and_index_document(
    upload: UploadFile,
    title: str | None,
    settings: BackendSettings,
) -> DocumentUploadResponse:
    original_name = (upload.filename or "").strip()
    if not original_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing filename in uploaded file.",
        )

    suffix = Path(original_name).suffix.lower()
    file_type = ALLOWED_EXTENSIONS.get(suffix)
    if file_type is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{suffix}'. Allowed formats: PDF, DOCX, TXT.",
        )

    payload = await upload.read()
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(payload) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Uploaded file exceeds maximum size of {settings.max_upload_bytes // (1024 * 1024)} MiB.",
        )

    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _sanitize_filename(original_name)
    stored_path = settings.uploads_dir / f"{uuid.uuid4().hex[:12]}_{safe_name}"
    stored_path.write_bytes(payload)

    runtime = get_engine_runtime(settings)
    try:
        extracted_text = runtime.extract_file_text(stored_path)
    except Exception as exc:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Failed to parse {file_type} document: {exc}",
        ) from exc

    if not extracted_text or not extracted_text.strip():
        stored_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Extracted text from '{original_name}' is empty (no indexable text).",
        )

    resolved_title = (title or "").strip() or Path(original_name).stem.strip() or original_name
    doc_id, token_count = runtime.add_document(
        extracted_text, title=resolved_title, file_path=stored_path
    )
    uploaded_at = utc_now_iso()

    with db_session(settings.db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO documents (
                doc_id, title, filename, storage_path, file_type,
                file_size_bytes, token_count, uploaded_at, deleted_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'active')
            """,
            (
                doc_id,
                resolved_title,
                original_name,
                str(stored_path),
                file_type,
                len(payload),
                token_count,
                uploaded_at,
            ),
        )

    return DocumentUploadResponse(
        document=DocumentRecordModel(
            doc_id=doc_id,
            title=resolved_title,
            filename=original_name,
            file_type=file_type,  # type: ignore[arg-type]
            file_size_bytes=len(payload),
            token_count=token_count,
            uploaded_at=uploaded_at,
            deleted_at=None,
            status="active",
        )
    )


def delete_document_by_id(
    doc_id: int,
    settings: BackendSettings,
) -> DocumentDeleteResponse:
    with db_session(settings.db_path) as conn:
        row = conn.execute(
            "SELECT doc_id, status FROM documents WHERE doc_id = ?", (doc_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document doc_id={doc_id} not found.",
            )
        if row["status"] == "deleted":
            return DocumentDeleteResponse(doc_id=doc_id, deleted=False)

    runtime = get_engine_runtime(settings)
    tombstoned = runtime.delete_document(doc_id)

    with db_session(settings.db_path) as conn:
        conn.execute(
            "UPDATE documents SET status = 'deleted', deleted_at = ? WHERE doc_id = ?",
            (utc_now_iso(), doc_id),
        )

    return DocumentDeleteResponse(doc_id=doc_id, deleted=bool(tombstoned or True))
