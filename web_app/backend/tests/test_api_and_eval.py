"""Comprehensive integration & unit test suite for ViSearch FastAPI backend (Member #4)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import time
from pathlib import Path

from docx import Document as DocxDocument
from fastapi.testclient import TestClient
import pymupdf
import pytest

from backend.adapters.engine_loader import (
    COMPACT_SEGMENT_THRESHOLD,
    ExternalEngineRuntime,
    _compute_bktree_min_df,
    get_engine_runtime,
    reset_runtime_cache,
)
from backend.app import create_app
from backend.config import get_settings
from backend.db import assert_no_fts, connect_sqlite, db_session
from backend.scripts.pooling_n4 import export_pool_csv, import_judgments_csv
from backend.scripts.verify_metrics import verify_and_export

TEST_SECRET = "test-better-auth-secret-32-characters-long"
TEST_ORG = "trr-vju-visearch"


def _make_signed_cookie(token: str, secret: str = TEST_SECRET) -> str:
    sig = base64.b64encode(
        hmac.new(secret.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).digest()
    ).decode("ascii")
    return f"{token}.{sig}"


def _seed_auth_sessions(db_path: Path) -> None:
    now_ms = int(time.time() * 1000)
    future_ms = now_ms + 3600 * 1000
    expired_ms = now_ms - 3600 * 1000

    with db_session(db_path) as conn:
        # 1. Valid organization owner
        conn.execute(
            """
            INSERT INTO "user" (id, name, email, email_verified, org_role, github_org, created_at, updated_at)
            VALUES ('u_owner', 'Org Owner', 'owner@visearch.vn', 1, 'owner', ?, ?, ?)
            """,
            (TEST_ORG, now_ms, now_ms),
        )
        conn.execute(
            """
            INSERT INTO "session" (id, expires_at, token, created_at, updated_at, user_id)
            VALUES ('s_owner', ?, 'tok_owner_valid', ?, ?, 'u_owner')
            """,
            (future_ms, now_ms, now_ms),
        )
        conn.execute(
            """
            INSERT INTO "session" (id, expires_at, token, created_at, updated_at, user_id)
            VALUES ('s_expired', ?, 'tok_owner_expired', ?, ?, 'u_owner')
            """,
            (expired_ms, now_ms, now_ms),
        )

        # 2. Regular member (non-owner) -> must receive 403 Forbidden
        conn.execute(
            """
            INSERT INTO "user" (id, name, email, email_verified, org_role, github_org, created_at, updated_at)
            VALUES ('u_member', 'Org Member', 'member@visearch.vn', 1, 'member', ?, ?, ?)
            """,
            (TEST_ORG, now_ms, now_ms),
        )
        conn.execute(
            """
            INSERT INTO "session" (id, expires_at, token, created_at, updated_at, user_id)
            VALUES ('s_member', ?, 'tok_member_non_owner', ?, ?, 'u_member')
            """,
            (future_ms, now_ms, now_ms),
        )


@pytest.fixture()
def client_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "shared" / "sqlite"
    uploads_dir = tmp_path / "shared" / "uploads"
    index_dir = tmp_path / "shared" / "index_state"

    monkeypatch.setenv("VISEARCH_DATA_DIR", str(data_dir))
    monkeypatch.setenv("VISEARCH_DB_FILENAME", "visearch.db")
    monkeypatch.setenv("VISEARCH_UPLOADS_DIR", str(uploads_dir))
    monkeypatch.setenv("VISEARCH_INDEX_DIR", str(index_dir))
    monkeypatch.setenv("BETTER_AUTH_SECRET", TEST_SECRET)
    monkeypatch.setenv("GITHUB_ORG_NAME", TEST_ORG)

    reset_runtime_cache()
    app = create_app()
    with TestClient(app) as client:
        _seed_auth_sessions(data_dir / "visearch.db")
        yield client, data_dir / "visearch.db", tmp_path
    reset_runtime_cache()


def test_initial_empty_index_and_no_fts5(client_env) -> None:
    client, db_path, _ = client_env

    # Health check confirms external visearch-dev engine & 0 initial active docs
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["active_docs"] == 0
    assert body["deleted_docs"] == 0

    # Verify SQLite is in WAL mode and contains zero FTS5 tables
    conn = connect_sqlite(db_path)
    try:
        assert_no_fts(conn)
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(mode).lower() == "wal"
    finally:
        conn.close()


def test_auth_guards_on_protected_endpoints(client_env) -> None:
    client, _db_path, _ = client_env

    protected_gets = [
        "/api/documents",
        "/api/admin/stats",
        "/api/eval/metrics",
        "/api/eval/benchmark",
    ]
    for path in protected_gets:
        # Unauthenticated -> 401
        assert client.get(path).status_code == 401
        # Expired token -> 401
        assert (
            client.get(path, headers={"Authorization": "Bearer tok_owner_expired"}).status_code
            == 401
        )
        # Tampered cookie -> 401
        client.cookies.set("better-auth.session_token", "tok_owner_valid.bad_signature")
        assert client.get(path).status_code == 401
        client.cookies.clear()
        # Non-owner org member -> 403
        assert (
            client.get(path, headers={"Authorization": "Bearer tok_member_non_owner"}).status_code
            == 403
        )
        # Valid owner Bearer token -> 200
        assert (
            client.get(path, headers={"Authorization": "Bearer tok_owner_valid"}).status_code
            == 200
        )

    # Also verify HMAC-signed BetterAuth cookie authentication works
    signed_cookie = _make_signed_cookie("tok_owner_valid")
    client.cookies.set("better-auth.session_token", signed_cookie)
    res_cookie = client.get("/api/admin/stats")
    client.cookies.clear()
    assert res_cookie.status_code == 200


def test_full_upload_txt_pdf_docx_search_ast_and_tombstone_delete(client_env) -> None:
    client, _db_path, _ = client_env
    owner_headers = {"Authorization": "Bearer tok_owner_valid"}

    # 1. Upload TXT document
    txt_bytes = (
        "Thông tư hướng dẫn quản lý ngân sách nhà nước và thuế thu nhập doanh nghiệp tại Việt Nam."
    ).encode("utf-8")
    r_txt = client.post(
        "/api/documents/upload",
        headers=owner_headers,
        files={"file": ("thong_tu_thue.txt", txt_bytes, "text/plain")},
        data={"title": "Thông tư quản lý ngân sách và thuế"},
    )
    assert r_txt.status_code == 200, r_txt.text
    doc0 = r_txt.json()["document"]
    assert doc0["doc_id"] == 0
    assert doc0["file_type"] == "TXT"

    # 2. Upload DOCX document
    docx_buf = io.BytesIO()
    doc_obj = DocxDocument()
    doc_obj.add_paragraph(
        "Luật doanh nghiệp nhà nước quy định quyền và nghĩa vụ của doanh nghiệp công ích."
    )
    doc_obj.save(docx_buf)
    r_docx = client.post(
        "/api/documents/upload",
        headers=owner_headers,
        files={
            "file": (
                "luat_doanh_nghiep.docx",
                docx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"title": "Luật Doanh nghiệp Nhà nước"},
    )
    assert r_docx.status_code == 200, r_docx.text
    doc1 = r_docx.json()["document"]
    assert doc1["doc_id"] == 1
    assert doc1["file_type"] == "DOCX"

    # 3. Upload PDF document
    pdf_doc = pymupdf.open()
    page = pdf_doc.new_page()
    page.insert_text(
        (72, 72),
        "Thuật toán tìm kiếm văn bản tiếng Việt với chỉ mục ngược nén Elias-Fano và WAND.",
        fontname="helv",
    )
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    r_pdf = client.post(
        "/api/documents/upload",
        headers=owner_headers,
        files={"file": ("visearch_wand.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Tài liệu kỹ thuật WAND"},
    )
    assert r_pdf.status_code == 200, r_pdf.text
    assert r_pdf.json()["document"]["file_type"] == "PDF"

    # Reject unsupported file extension cleanly
    r_bad = client.post(
        "/api/documents/upload",
        headers=owner_headers,
        files={"file": ("malware.exe", b"binary", "application/octet-stream")},
    )
    assert r_bad.status_code == 400

    # 4. BM25 search with <mark> snippet and AST JSON
    s_bm25 = client.post(
        "/api/search",
        json={
            "query": "ngân sách nhà nước thuế",
            "mode": "bm25",
            "top_k": 10,
            "fuzzy": True,
            "accent_insensitive": False,
        },
    )
    assert s_bm25.status_code == 200
    bm25_body = s_bm25.json()
    assert bm25_body["status"] == "ok"
    assert bm25_body["total_hits"] >= 1
    assert bm25_body["results"][0]["doc_id"] == 0
    assert bm25_body["results"][0]["score"] is not None
    assert "<mark>" in bm25_body["results"][0]["snippet_html"]
    assert bm25_body["ast_raw"] is not None
    assert bm25_body["ast_optimized"] is not None
    assert "parse_ms" in bm25_body["timings"]
    assert "core_ms" in bm25_body["timings"]
    assert "snippet_ms" in bm25_body["timings"]

    # 5. Accent-insensitive search (không dấu) + TF-IDF mode
    s_noacc = client.post(
        "/api/search",
        json={
            "query": "luat doanh nghiep",
            "mode": "tfidf",
            "top_k": 10,
            "fuzzy": True,
            "accent_insensitive": True,
        },
    )
    assert s_noacc.status_code == 200
    assert any(r["doc_id"] == 1 for r in s_noacc.json()["results"])

    # 6. Boolean search with De Morgan & difference optimization (`NOT (thuế OR "văn bản")`)
    s_bool = client.post(
        "/api/search",
        json={
            "query": 'doanh nghiệp AND NOT "ngân sách nhà nước"',
            "mode": "boolean",
            "top_k": 10,
            "fuzzy": True,
            "accent_insensitive": False,
        },
    )
    assert s_bool.status_code == 200
    bool_body = s_bool.json()
    assert bool_body["doc_ids"] == [1]
    assert "diff" in bool_body["ast_optimized"]["label"]

    # 7. Malformed Boolean syntax returns structured 400 with error_pos without crashing
    s_err = client.post(
        "/api/search",
        json={"query": "thuế AND (", "mode": "boolean"},
    )
    assert s_err.status_code == 400
    err_body = s_err.json()
    assert err_body["status"] == "error"
    assert err_body["error_pos"] is not None

    # 8. Delete doc_id=1 -> tombstone excludes it immediately from search
    r_del = client.delete("/api/documents/1", headers=owner_headers)
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True

    s_after_del = client.post(
        "/api/search",
        json={
            "query": 'doanh nghiệp AND NOT "ngân sách nhà nước"',
            "mode": "boolean",
        },
    )
    assert s_after_del.status_code == 200
    assert 1 not in s_after_del.json()["doc_ids"]

    # 9. Admin stats reflects active=2, deleted=1, live_index codecs, and logged query latencies
    stats_res = client.get("/api/admin/stats", headers=owner_headers)
    assert stats_res.status_code == 200
    st = stats_res.json()
    assert st["active_docs"] == 2
    assert st["deleted_docs"] == 1
    assert st["total_queries_logged"] >= 4
    assert any(c["source"] == "live_index" for c in st["codec_comparison"])


def test_eval_endpoints_and_standalone_scripts(client_env) -> None:
    client, db_path, tmp_path = client_env
    owner_headers = {"Authorization": "Bearer tok_owner_valid"}

    m_res = client.get("/api/eval/metrics", headers=owner_headers)
    assert m_res.status_code == 200
    m = m_res.json()
    assert m["num_queries"] >= 50
    assert 0.5 <= m["precision_at_k"] <= 1.0
    assert 0.5 <= m["map_score"] <= 1.0
    assert 0.7 <= m["ndcg_at_k"] <= 1.0
    assert m["cohen_kappa"]["graded_kappa"] > 0.75
    assert m["data_origin"] == "seeded_demo_baseline"
    assert m["is_seeded_baseline"] is True

    b_res = client.get("/api/eval/benchmark", headers=owner_headers)
    assert b_res.status_code == 200
    b = b_res.json()
    assert len(b["rows"]) >= 2
    assert b["targets"]["latency_passed"] is True
    assert b["targets"]["index_size_passed"] is True
    assert b["targets"]["ndcg_passed"] is True
    assert b["data_origin"] == "hybrid_tv3_verified_and_reference"
    assert b["rows"][0]["metric_provenance"]["ndcg_at_10"] == "verified_tv3_100k"

    # Exercise standalone pooling export/import & metric verifier scripts
    csv_out = tmp_path / "eval_out" / "pooled.csv"
    exported = export_pool_csv(None, None, csv_out, db_path, top_k=20)
    assert exported >= 1000
    imported = import_judgments_csv(csv_out, db_path)
    assert imported["imported_pairs"] == exported

    m_after_import = client.get("/api/eval/metrics", headers=owner_headers).json()
    assert m_after_import["data_origin"] == "imported_pooled_judgments"
    assert m_after_import["is_seeded_baseline"] is False

    snap_dir = tmp_path / "eval_out" / "snapshots"
    snap = verify_and_export(db_path, out_dir=snap_dir, k=10)
    assert (snap_dir / "eval_snapshot.json").is_file()
    assert (snap_dir / "benchmark_comparison.csv").is_file()
    assert snap["n3_n4_checks"]["ndcg_drop_le_0_02_pass"] is True  # type: ignore[index]


def test_health_lightweight_codec_cache_lazy_bktree_and_segment_compaction(
    client_env,
) -> None:
    client, _db_path, tmp_path = client_env
    settings = get_settings()
    runtime = get_engine_runtime(settings)
    if runtime.is_mock:
        pytest.skip("ExternalEngineRuntime tests require visearch-dev engine modules")
    assert isinstance(runtime, ExternalEngineRuntime)

    # 1. Adaptive bktree_min_df scaling
    assert _compute_bktree_min_df(3) == 1
    assert _compute_bktree_min_df(1_000) == 2
    assert _compute_bktree_min_df(10_000) == 5

    # 2. Add initial documents and verify /api/health does NOT build live_codecs cache
    runtime.add_document(
        "Nghị định quy định luật thuế thu nhập doanh nghiệp nhà nước.",
        title="Thuế DN",
    )
    runtime.add_document(
        "Uỷ ban nhân dân thành phố Hồ Chí Minh ban hành quyết định hành chính.",
        title="Ủy ban",
    )
    runtime.add_document(
        "Bộ Tài chính hướng dẫn thuế giá trị gia tăng và ngân sách.",
        title="Thuế GTGT",
    )
    assert runtime._live_codecs_dirty is True

    h_res = client.get("/api/health")
    assert h_res.status_code == 200
    assert h_res.json()["active_docs"] == 3
    # /api/health must not trigger 3-codec re-encoding
    assert runtime._live_codecs_dirty is True

    # 3. Calling get_stats_snapshot() computes and caches live_codecs; second call reuses cache
    snap1 = runtime.get_stats_snapshot()
    assert runtime._live_codecs_dirty is False
    cached_ref = runtime._live_codecs_cache
    assert cached_ref is not None
    snap2 = runtime.get_stats_snapshot()
    assert snap2["live_codecs"] is cached_ref

    # 4. In-vocabulary free-text WAND query with fuzzy=True must NOT build BKTree
    assert len(runtime.boolean_service._bk_trees) == 0
    in_vocab = runtime.search(
        "thuế doanh nghiệp",
        mode="bm25",
        top_k=5,
        fuzzy=True,
        fuzzy_max_dist=2,
        accent_insensitive=False,
    )
    assert in_vocab["status"] == "ok"
    assert in_vocab["ast_raw"] is not None
    assert len(runtime.boolean_service._bk_trees) == 0

    # OOV typo query builds BKTree lazily and returns spell_corrections
    oov_res = runtime.search(
        "thuếe doanh nghiệp",
        mode="bm25",
        top_k=5,
        fuzzy=True,
        fuzzy_max_dist=2,
        accent_insensitive=False,
    )
    assert oov_res["status"] == "ok"
    assert "thuếe" in oov_res["spell_corrections"]
    assert "thuế" in oov_res["fuzzy_terms"]
    assert len(runtime.boolean_service._bk_trees) == 1

    # 5. Periodic segment compaction bounds segment count and cleans up orphaned .bin files
    comp_index_dir = tmp_path / "compaction_index"
    comp_rt = ExternalEngineRuntime(settings.engine_path, comp_index_dir)
    for idx in range(COMPACT_SEGMENT_THRESHOLD + 6):
        comp_rt.add_document(
            f"Tài liệu kiểm thử nén phân đoạn số {idx} về luật thuế và ngân sách nhà nước.",
            title=f"Doc {idx}",
        )
    assert comp_rt.delete_document(2) is True

    seg_acc_files = list(comp_index_dir.glob("seg_accent_*.bin"))
    seg_noacc_files = list(comp_index_dir.glob("seg_noaccent_*.bin"))
    comp_stats = comp_rt.vi_index.get_stats()
    assert comp_stats["accent"]["segments"] <= COMPACT_SEGMENT_THRESHOLD
    assert len(seg_acc_files) == comp_stats["accent"]["segments"]
    assert len(seg_noacc_files) == comp_stats["no_accent"]["segments"]

    # Reload after compaction preserves active docs, tombstones, and <mark> snippets
    reloaded = ExternalEngineRuntime(settings.engine_path, comp_index_dir)
    counts = reloaded.get_health_counts()
    assert counts["active_docs"] == COMPACT_SEGMENT_THRESHOLD + 5
    assert counts["deleted_docs"] == 1
    rel_search = reloaded.search(
        "ngân sách",
        mode="bm25",
        top_k=30,
        fuzzy=False,
        fuzzy_max_dist=2,
        accent_insensitive=False,
    )
    assert rel_search["status"] == "ok"
    assert 2 not in rel_search["doc_ids"]
    assert "<mark>" in rel_search["results"][0]["snippet_html"]


def test_skeleton_readme_dirs_do_not_crash_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test: skeleton core_index/query_engine/vn_ranker dirs with only README.md
    must fall back cleanly to MockFallbackRuntime instead of raising ModuleNotFoundError.
    """
    skeleton_root = tmp_path / "skeleton_engine"
    for pkg in ("core_index", "query_engine", "vn_ranker"):
        pkg_dir = skeleton_root / pkg
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "README.md").write_text("# stub\n", encoding="utf-8")

    monkeypatch.setenv("VISEARCH_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("VISEARCH_UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("VISEARCH_INDEX_DIR", str(tmp_path / "index"))
    monkeypatch.setenv("VISEARCH_ENGINE_PATH", str(skeleton_root))
    monkeypatch.setenv("BETTER_AUTH_SECRET", TEST_SECRET)

    reset_runtime_cache()
    app = create_app()
    with TestClient(app) as client:
        res = client.get("/api/health")
        assert res.status_code == 200
        assert res.json()["engine_mode"] == "mock_fallback"
    reset_runtime_cache()
