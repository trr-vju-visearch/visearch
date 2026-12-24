# ViSearch Backend Service Layer (Member #4)

FastAPI service layer (`web_app/backend`) providing REST endpoints, BetterAuth session/owner verification, SQLite metadata & query latency logging (`WAL` mode, zero FTS5), and standalone IR evaluation / Pyserini benchmark tooling on top of the external `visearch-dev` search engine (`core_index`, `query_engine`, `vn_ranker`).

## Environment Variables

Copy `.env.example` to `.env` when running outside Docker Compose:

| Variable | Default / Example | Description |
| :--- | :--- | :--- |
| `VISEARCH_DATA_DIR` | `../../shared/sqlite` | Directory storing `visearch.db` (`WAL` mode + `-wal`/`-shm` files). |
| `VISEARCH_DB_FILENAME` | `visearch.db` | SQLite filename inside `VISEARCH_DATA_DIR`. |
| `VISEARCH_UPLOADS_DIR` | `../../shared/uploads` | Directory storing uploaded `.pdf`, `.docx`, `.txt` files. |
| `VISEARCH_INDEX_DIR` | `../../shared/index_state` | Directory storing incremental `ViSearchIndex` segments & cached extracted texts. |
| `VISEARCH_ENGINE_PATH` | `../..` | Root directory containing `core_index`, `query_engine`, and `vn_ranker` (auto-detects `/opt/visearch-engine` or sibling `../visearch-dev` when unset). |
| `BETTER_AUTH_SECRET` | *(>= 32 chars)* | Shared HMAC-SHA256 secret matching SvelteKit BetterAuth. |
| `GITHUB_ORG_NAME` | `trr-vju-visearch` | GitHub organization required for owner-only routes (`/api/documents*`, `/api/admin/*`, `/api/eval/*`). |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Allowed CORS origins. |

## Local Development & Testing (`uv`)

```powershell
# Start FastAPI dev server on http://127.0.0.1:8000
uv run uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000

# Run backend API, engine integration, and evaluation test suite
uv run pytest -v
```

## Standalone IR Evaluation & Demo Data Scripts

```powershell
# Verify Precision@k, MAP, nDCG@k, Cohen's Kappa, and export JSON/CSV snapshots
uv run visearch-eval-verify --k 10 --out-dir data/eval_snapshots

# Export/import depth-20 pooled dual-annotator judgments & compute Cohen's Kappa
uv run visearch-eval-pool --action kappa
uv run visearch-eval-pool --action export --csv data/n4_pooled_judgments.csv --top-k 20
uv run visearch-eval-pool --action import --csv data/n4_pooled_judgments.csv

# Run Pyserini/Lucene BM25 reference benchmark using Member 3's Vietnamese tokenizer (requires JDK 21 + pyserini)
uv run visearch-eval-lucene --corpus path/to/corpus_100k.jsonl.gz --work-dir data/lucene_eval

# Seed 25 Vietnamese demo documents (TXT/DOCX/PDF + 1 tombstone + 48 live queries) against a running backend with an active owner session
uv run python -m backend.scripts.seed_demo
```
