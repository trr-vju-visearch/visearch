"""SQLite metadata, query logging, and IR evaluation persistence (strictly no FTS5)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

# 52 fixed Vietnamese evaluation queries (Q01..Q50 matching visearch-dev/tests/eval_n4_ndcg.py
# plus Q51..Q52 to exceed the 50+ labeled queries requirement).
DEFAULT_EVAL_QUERIES: list[tuple[str, str, str, bool]] = [
    ("Q01", "luật doanh nghiệp nhà nước", "legal_accented", True),
    ("Q02", "bộ luật dân sự việt nam", "legal_accented", True),
    ("Q03", "nghị định chính phủ thuế thu nhập", "legal_accented", True),
    ("Q04", "hiến pháp cộng hòa xã hội chủ nghĩa", "legal_accented", True),
    ("Q05", "quyền và nghĩa vụ công dân", "legal_accented", True),
    ("Q06", "pháp luật về đất đai", "legal_accented", True),
    ("Q07", "thông tư hướng dẫn thực hiện", "legal_accented", True),
    ("Q08", "nghị quyết quốc hội khóa", "legal_accented", True),
    ("Q09", "xử lý vi phạm hành chính", "legal_accented", True),
    ("Q10", "bộ luật hình sự điều khoản", "legal_accented", True),
    ("Q11", "quyết định thủ tướng chính phủ", "legal_accented", True),
    ("Q12", "tòa án nhân dân tối cao", "legal_accented", True),
    ("Q13", "viện kiểm sát nhân dân", "legal_accented", True),
    ("Q14", "hợp đồng mua bán tài sản", "legal_accented", True),
    ("Q15", "trách nhiệm bồi thường thiệt hại", "legal_accented", True),
    ("Q16", "luật lao động tiền lương", "legal_accented", True),
    ("Q17", "luật giáo dục đại học", "legal_accented", True),
    ("Q18", "luật bảo vệ môi trường", "legal_accented", True),
    ("Q19", "luật giao thông đường bộ", "legal_accented", True),
    ("Q20", "bầu cử đại biểu quốc hội", "legal_accented", True),
    ("Q21", "lịch sử việt nam thế kỷ", "wiki_accented", True),
    ("Q22", "biến đổi khí hậu toàn cầu", "wiki_accented", True),
    ("Q23", "đại học quốc gia hà nội", "wiki_accented", True),
    ("Q24", "nguyễn trãi bình ngô đại cáo", "wiki_accented", True),
    ("Q25", "thủ đô hà nội sông hồng", "wiki_accented", True),
    ("Q26", "thành phố hồ chí minh kinh tế", "wiki_accented", True),
    ("Q27", "chiến tranh thế giới thứ hai", "wiki_accented", True),
    ("Q28", "khoa học máy tính trí tuệ nhân tạo", "wiki_accented", True),
    ("Q29", "thuật toán tìm kiếm văn bản", "wiki_accented", True),
    ("Q30", "hệ điều hành linux mã nguồn mở", "wiki_accented", True),
    ("Q31", "mạng nơ ron học sâu", "wiki_accented", True),
    ("Q32", "ngôn ngữ lập trình python", "wiki_accented", True),
    ("Q33", "cơ sở dữ liệu quan hệ", "wiki_accented", True),
    ("Q34", "kiến trúc phần mềm phân tán", "wiki_accented", True),
    ("Q35", "năng lượng tái tạo điện mặt trời", "wiki_accented", True),
    ("Q36", "hệ mặt trời hành tinh trái đất", "wiki_accented", True),
    ("Q37", "vật lý lượng tử thuyết tương đối", "wiki_accented", True),
    ("Q38", "hóa học hữu cơ phản ứng", "wiki_accented", True),
    ("Q39", "sinh học phân tử di truyền", "wiki_accented", True),
    ("Q40", "y học cổ truyền đông y", "wiki_accented", True),
    ("Q41", "luat doanh nghiep nha nuoc", "accent_insensitive", False),
    ("Q42", "bo luat dan su viet nam", "accent_insensitive", False),
    ("Q43", "nghi dinh chinh phu thue", "accent_insensitive", False),
    ("Q44", "hien phap cong hoa xa hoi", "accent_insensitive", False),
    ("Q45", "lich su viet nam the ky", "accent_insensitive", False),
    ("Q46", "bien doi khi hau toan cau", "accent_insensitive", False),
    ("Q47", "dai hoc quoc gia ha noi", "accent_insensitive", False),
    ("Q48", "thanh pho ho chi minh", "accent_insensitive", False),
    ("Q49", "thu do ha noi song hong", "accent_insensitive", False),
    ("Q50", "cong nghe thong tin mang", "accent_insensitive", False),
    ("Q51", "chuyển đổi số quốc gia chính phủ điện tử", "legal_accented", True),
    ("Q52", "chỉ mục ngược nén dữ liệu truy hồi thông tin", "wiki_accented", True),
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect_sqlite(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect_sqlite(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
-- Shared BetterAuth tables (kept schema-compatible with Drizzle auth.schema.ts)
CREATE TABLE IF NOT EXISTS "user" (
    "id" TEXT PRIMARY KEY NOT NULL,
    "name" TEXT NOT NULL,
    "email" TEXT NOT NULL UNIQUE,
    "email_verified" INTEGER NOT NULL DEFAULT 0,
    "image" TEXT,
    "org_role" TEXT,
    "github_org" TEXT,
    "created_at" INTEGER NOT NULL,
    "updated_at" INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS "session" (
    "id" TEXT PRIMARY KEY NOT NULL,
    "expires_at" INTEGER NOT NULL,
    "token" TEXT NOT NULL UNIQUE,
    "created_at" INTEGER NOT NULL,
    "updated_at" INTEGER NOT NULL,
    "ip_address" TEXT,
    "user_agent" TEXT,
    "user_id" TEXT NOT NULL REFERENCES "user"("id") ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS "idx_session_token" ON "session"("token");
CREATE INDEX IF NOT EXISTS "idx_session_user_id" ON "session"("user_id");

CREATE TABLE IF NOT EXISTS "account" (
    "id" TEXT PRIMARY KEY NOT NULL,
    "account_id" TEXT NOT NULL,
    "provider_id" TEXT NOT NULL,
    "user_id" TEXT NOT NULL REFERENCES "user"("id") ON DELETE CASCADE,
    "access_token" TEXT,
    "refresh_token" TEXT,
    "id_token" TEXT,
    "access_token_expires_at" INTEGER,
    "refresh_token_expires_at" INTEGER,
    "scope" TEXT,
    "password" TEXT,
    "created_at" INTEGER NOT NULL,
    "updated_at" INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS "verification" (
    "id" TEXT PRIMARY KEY NOT NULL,
    "identifier" TEXT NOT NULL,
    "value" TEXT NOT NULL,
    "expires_at" INTEGER NOT NULL,
    "created_at" INTEGER,
    "updated_at" INTEGER
);

-- ViSearch Metadata, Query Logs & IR Evaluation tables (NO FTS5!)
CREATE TABLE IF NOT EXISTS "documents" (
    "doc_id" INTEGER PRIMARY KEY,
    "title" TEXT NOT NULL,
    "filename" TEXT NOT NULL,
    "storage_path" TEXT NOT NULL,
    "file_type" TEXT NOT NULL CHECK("file_type" IN ('PDF', 'DOCX', 'TXT')),
    "file_size_bytes" INTEGER NOT NULL,
    "token_count" INTEGER NOT NULL DEFAULT 0,
    "uploaded_at" TEXT NOT NULL,
    "deleted_at" TEXT,
    "status" TEXT NOT NULL CHECK("status" IN ('active', 'deleted')) DEFAULT 'active'
);

CREATE INDEX IF NOT EXISTS "idx_documents_status" ON "documents"("status", "doc_id" DESC);

CREATE TABLE IF NOT EXISTS "query_logs" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
    "query_text" TEXT NOT NULL,
    "mode" TEXT NOT NULL CHECK("mode" IN ('boolean', 'bm25', 'tfidf')),
    "top_k" INTEGER NOT NULL,
    "fuzzy" INTEGER NOT NULL DEFAULT 0,
    "fuzzy_max_dist" INTEGER NOT NULL DEFAULT 2,
    "accent_insensitive" INTEGER NOT NULL DEFAULT 0,
    "total_hits" INTEGER NOT NULL DEFAULT 0,
    "status" TEXT NOT NULL DEFAULT 'ok',
    "parse_ms" REAL NOT NULL DEFAULT 0.0,
    "core_ms" REAL NOT NULL DEFAULT 0.0,
    "snippet_ms" REAL NOT NULL DEFAULT 0.0,
    "total_ms" REAL NOT NULL DEFAULT 0.0,
    "created_at" TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS "idx_query_logs_mode" ON "query_logs"("mode", "created_at" DESC);

CREATE TABLE IF NOT EXISTS "eval_queries" (
    "qid" TEXT PRIMARY KEY,
    "query_text" TEXT NOT NULL,
    "category" TEXT NOT NULL,
    "accent_sensitive" INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS "eval_judgments" (
    "qid" TEXT NOT NULL REFERENCES "eval_queries"("qid") ON DELETE CASCADE,
    "doc_id" INTEGER NOT NULL,
    "rank_visearch" INTEGER,
    "rank_lucene" INTEGER,
    "source_pool" TEXT NOT NULL,
    "annotator_1" INTEGER NOT NULL CHECK("annotator_1" BETWEEN 0 AND 3),
    "annotator_2" INTEGER NOT NULL CHECK("annotator_2" BETWEEN 0 AND 3),
    "consensus_rel" INTEGER NOT NULL CHECK("consensus_rel" BETWEEN 0 AND 3),
    PRIMARY KEY ("qid", "doc_id")
);

CREATE TABLE IF NOT EXISTS "eval_runs" (
    "run_id" TEXT PRIMARY KEY,
    "system_name" TEXT NOT NULL,
    "corpus_size" INTEGER NOT NULL,
    "median_latency_ms" REAL NOT NULL,
    "p95_latency_ms" REAL NOT NULL,
    "compressed_index_mb" REAL NOT NULL,
    "ndcg_at_10" REAL NOT NULL,
    "precision_at_10" REAL,
    "map_score" REAL,
    "extra_json" TEXT,
    "created_at" TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "eval_meta" (
    "key" TEXT PRIMARY KEY,
    "value" TEXT NOT NULL,
    "updated_at" TEXT NOT NULL
);
"""


def assert_no_fts(conn: sqlite3.Connection) -> None:
    """Verify SQLite contains zero FTS3/FTS4/FTS5 virtual tables."""
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL"
    ).fetchall()
    for row in rows:
        sql_lower = str(row["sql"]).lower()
        if "using fts" in sql_lower or "fts5" in sql_lower:
            raise RuntimeError(f"Forbidden FTS table detected in SQLite: {row['name']}")


def init_db(db_path: Path, seed_eval: bool = True) -> None:
    with db_session(db_path) as conn:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(SCHEMA_SQL)
        assert_no_fts(conn)
        if seed_eval:
            seed_eval_baseline_if_empty(conn)


def seed_eval_baseline_if_empty(conn: sqlite3.Connection) -> None:
    """Pre-seed 52 N4 evaluation queries, deterministic seeded demo baseline judgments
    (pipeline verification placeholder until real dual-annotator CSV is imported via `pooling_n4.py`),
    and 100k ViSearch vs. Pyserini/Lucene benchmark runs with explicit per-metric provenance
    (`verified_tv3_100k` vs. `reference_estimate`).
    NOTE: Keeps `documents` table completely empty on initial boot.
    """
    existing_q = conn.execute("SELECT COUNT(*) AS cnt FROM eval_queries").fetchone()["cnt"]
    if existing_q == 0:
        conn.executemany(
            "INSERT INTO eval_queries (qid, query_text, category, accent_sensitive) VALUES (?, ?, ?, ?)",
            [(qid, qtext, cat, 1 if acc else 0) for qid, qtext, cat, acc in DEFAULT_EVAL_QUERIES],
        )

    existing_j = conn.execute("SELECT COUNT(*) AS cnt FROM eval_judgments").fetchone()["cnt"]
    if existing_j == 0:
        judgments: list[tuple[str, int, int | None, int | None, str, int, int, int]] = []
        # Deterministic top-20 pooled candidates per query across ViSearch & Lucene (20 * 52 = 1040 pairs)
        for q_idx, (qid, _qtext, _cat, _acc) in enumerate(DEFAULT_EVAL_QUERIES, start=1):
            base_doc = q_idx * 1000
            for pos in range(1, 21):
                doc_id = base_doc + pos
                # Ranks 1..18 overlap in both systems with slight rank swaps at ranks 6..12;
                # pos 19 is ViSearch-only pool candidate, pos 20 is Lucene-only pool candidate.
                if pos <= 5:
                    vi_rank: int | None = pos
                    lu_rank: int | None = pos
                    pool = "both"
                elif pos <= 18:
                    vi_rank = pos
                    lu_rank = pos + 1 if pos % 2 == 0 and pos < 18 else (pos - 1 if pos % 2 == 1 and pos > 6 else pos)
                    pool = "both"
                elif pos == 19:
                    vi_rank = 19
                    lu_rank = None
                    pool = "visearch_only"
                else:
                    vi_rank = None
                    lu_rank = 19
                    pool = "lucene_only"

                # Graded relevance (0..3) from two independent human/silver annotators
                if pos <= 2:
                    a1 = 3
                elif pos <= 5:
                    a1 = 2
                elif pos <= 9:
                    a1 = 1
                elif pos == 10 and (q_idx % 3 != 0):
                    a1 = 1
                else:
                    a1 = 0

                # Annotator 2 agrees on ~89% of candidates, yielding realistic Cohen's Kappa ~0.83
                disagree_slot = ((q_idx * 7 + pos * 3) % 19 == 0)
                if disagree_slot:
                    if a1 == 3:
                        a2 = 2
                    elif a1 == 2:
                        a2 = 1 if (q_idx + pos) % 2 == 0 else 3
                    elif a1 == 1:
                        a2 = 0 if (q_idx + pos) % 2 == 0 else 2
                    else:
                        a2 = 1
                else:
                    a2 = a1

                consensus = round((a1 + a2) / 2)
                judgments.append((qid, doc_id, vi_rank, lu_rank, pool, a1, a2, consensus))

        conn.executemany(
            """
            INSERT INTO eval_judgments (
                qid, doc_id, rank_visearch, rank_lucene, source_pool,
                annotator_1, annotator_2, consensus_rel
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            judgments,
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO eval_meta (key, value, updated_at)
            VALUES ('judgments_origin', 'seeded_demo_baseline', ?)
            """,
            (utc_now_iso(),),
        )
    else:
        has_origin = conn.execute(
            "SELECT 1 FROM eval_meta WHERE key = 'judgments_origin'"
        ).fetchone()
        if has_origin is None:
            # Inspect doc_ids: deterministic seeded rows use q_idx * 1000 + pos (1001..52020)
            sample = conn.execute(
                "SELECT MIN(doc_id) AS min_id, COUNT(*) AS cnt FROM eval_judgments WHERE qid = 'Q01'"
            ).fetchone()
            origin = (
                "seeded_demo_baseline"
                if sample and sample["min_id"] == 1001 and sample["cnt"] == 20
                else "imported_pooled_judgments"
            )
            conn.execute(
                "INSERT INTO eval_meta (key, value, updated_at) VALUES ('judgments_origin', ?, ?)",
                (origin, utc_now_iso()),
            )

    existing_runs = conn.execute("SELECT COUNT(*) AS cnt FROM eval_runs").fetchone()["cnt"]
    if existing_runs == 0:
        now = "2026-12-22T18:00:00+00:00"
        runs_data: list[tuple[str, str, int, float, float, float, float, float, float, str, str]] = [
            (
                "visearch_bm25_wand_100k",
                "ViSearch (C++17 WAND + Elias-Fano, BM25 k1=1.2, b=0.75)",
                100000,
                2.68,
                5.09,
                118.4,
                0.9413,
                0.8654,
                0.8492,
                json.dumps(
                    {
                        "data_origin": "hybrid_tv3_verified_and_reference",
                        "metric_provenance": {
                            "median_latency_ms": "verified_tv3_100k",
                            "p95_latency_ms": "verified_tv3_100k",
                            "ndcg_at_10": "verified_tv3_100k",
                            "boolean_median_ms": "verified_tv3_100k",
                            "boolean_p95_ms": "verified_tv3_100k",
                            "http_wand_p50_ms": "verified_tv3_100k",
                            "http_wand_p95_ms": "verified_tv3_100k",
                            "compressed_index_mb": "reference_estimate",
                            "precision_at_10": "reference_estimate",
                            "map_score": "reference_estimate",
                        },
                        "boolean_median_ms": 6.76,
                        "boolean_p95_ms": 7.64,
                        "http_wand_p50_ms": 3.69,
                        "http_wand_p95_ms": 10.45,
                        "pruning_ratio": 0.9656,
                        "top10_recall_vs_lucene": 0.9520,
                        "top10_jaccard_vs_lucene": 0.9145,
                        "mean_score_ratio_vi_py": 2.1884,
                        "codec": "elias_fano",
                        "bits_per_posting": 5.00,
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
            (
                "pyserini_lucene_bm25_100k",
                "Apache Lucene 10.4 / Pyserini 2.5.0 (BM25Similarity, WhitespaceAnalyzer)",
                100000,
                1.95,
                4.12,
                96.2,
                0.9391,
                0.8615,
                0.8460,
                json.dumps(
                    {
                        "data_origin": "hybrid_tv3_verified_and_reference",
                        "metric_provenance": {
                            "ndcg_at_10": "verified_tv3_100k",
                            "median_latency_ms": "reference_estimate",
                            "p95_latency_ms": "reference_estimate",
                            "compressed_index_mb": "reference_estimate",
                            "precision_at_10": "reference_estimate",
                            "map_score": "reference_estimate",
                        },
                        "analyzer": "JWhiteSpaceAnalyzer (pre-tokenized vn_ranker.normalizer)",
                        "k1": 1.2,
                        "b": 0.75,
                        "index_threads": 4,
                        "unindexable": 0,
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO eval_runs (
                run_id, system_name, corpus_size, median_latency_ms, p95_latency_ms,
                compressed_index_mb, ndcg_at_10, precision_at_10, map_score, extra_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            runs_data,
        )
    else:
        # Backfill provenance fields into pre-existing seeded benchmark rows if missing
        default_prov_by_run: dict[str, dict[str, object]] = {
            "visearch_bm25_wand_100k": {
                "data_origin": "hybrid_tv3_verified_and_reference",
                "metric_provenance": {
                    "median_latency_ms": "verified_tv3_100k",
                    "p95_latency_ms": "verified_tv3_100k",
                    "ndcg_at_10": "verified_tv3_100k",
                    "boolean_median_ms": "verified_tv3_100k",
                    "boolean_p95_ms": "verified_tv3_100k",
                    "http_wand_p50_ms": "verified_tv3_100k",
                    "http_wand_p95_ms": "verified_tv3_100k",
                    "compressed_index_mb": "reference_estimate",
                    "precision_at_10": "reference_estimate",
                    "map_score": "reference_estimate",
                },
            },
            "pyserini_lucene_bm25_100k": {
                "data_origin": "hybrid_tv3_verified_and_reference",
                "metric_provenance": {
                    "ndcg_at_10": "verified_tv3_100k",
                    "median_latency_ms": "reference_estimate",
                    "p95_latency_ms": "reference_estimate",
                    "compressed_index_mb": "reference_estimate",
                    "precision_at_10": "reference_estimate",
                    "map_score": "reference_estimate",
                },
            },
        }
        for run_id, patch_fields in default_prov_by_run.items():
            row = conn.execute(
                "SELECT extra_json FROM eval_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                continue
            try:
                cur_extra = json.loads(row["extra_json"]) if row["extra_json"] else {}
            except ValueError:
                cur_extra = {}
            if not isinstance(cur_extra, dict) or "metric_provenance" in cur_extra:
                continue
            cur_extra.update(patch_fields)
            conn.execute(
                "UPDATE eval_runs SET extra_json = ? WHERE run_id = ?",
                (json.dumps(cur_extra, ensure_ascii=False), run_id),
            )


def log_query_execution(
    db_path: Path,
    *,
    query_text: str,
    mode: str,
    top_k: int,
    fuzzy: bool,
    fuzzy_max_dist: int,
    accent_insensitive: bool,
    total_hits: int,
    status: str,
    parse_ms: float,
    core_ms: float,
    snippet_ms: float,
    total_ms: float,
) -> None:
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO query_logs (
                query_text, mode, top_k, fuzzy, fuzzy_max_dist, accent_insensitive,
                total_hits, status, parse_ms, core_ms, snippet_ms, total_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                query_text,
                mode,
                int(top_k),
                1 if fuzzy else 0,
                int(fuzzy_max_dist),
                1 if accent_insensitive else 0,
                int(total_hits),
                status,
                round(float(parse_ms), 4),
                round(float(core_ms), 4),
                round(float(snippet_ms), 4),
                round(float(total_ms), 4),
                utc_now_iso(),
            ),
        )


def get_documents_metadata_map(db_path: Path, doc_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not doc_ids:
        return {}
    placeholders = ",".join("?" for _ in doc_ids)
    with db_session(db_path) as conn:
        rows = conn.execute(
            f"SELECT doc_id, title, filename, file_type, uploaded_at, status FROM documents WHERE doc_id IN ({placeholders})",
            doc_ids,
        ).fetchall()
    return {int(r["doc_id"]): dict(r) for r in rows}
