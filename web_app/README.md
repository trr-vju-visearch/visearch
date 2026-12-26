# ViSearch Web Application (Member #4)

Full-stack web interface and evaluation service for **ViSearch** (Vietnamese Document Search Engine with Inverted Index):

- **Frontend (`./frontend`):** SvelteKit 3 + Svelte 5 + mobile-responsive UI (`360px+` mobile drawer, adaptive single/split Svelte Flow AST Query Tree Visualizer, mobile document cards, non-overlapping latency chart) + optional **Vietnamese / English (`VI` / `EN`)** display language + **Dark / Light mode** + BetterAuth (GitHub OAuth enforcing `trr-vju-visearch` owner role, supporting simultaneous local `http://localhost:3000` and Cloudflare Tunnel / reverse-proxy HTTPS deployments via `server.mjs`).
- **Backend (`./backend`):** FastAPI + SQLite (`WAL` mode, metadata/logs/evaluation only — no FTS5) + thin route adapters integrating the external core search engine (`visearch-dev`) + standalone IR evaluation & Pyserini/Lucene benchmark scripts.
- **Deployment (`docker-compose.yml`):** Multi-container Docker Compose stack mounting shared SQLite storage at `../shared/sqlite:/app/data`.

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` (or configure `frontend/.env`) with `BETTER_AUTH_SECRET`, `GITHUB_CLIENT_ID`, and `GITHUB_CLIENT_SECRET`.
   *(If running from a split branch checkout where `core_index/`, `query_engine/`, and `vn_ranker/` reside in a sibling `../visearch-dev` directory, also set `VISEARCH_ENGINE_PATH=../../visearch-dev` in `web_app/.env`.)*
2. Start both services:
   ```bash
   docker compose up --build
   ```
3. Access:
   - **Frontend UI:** `http://localhost:3000` (`/`, `/query-tree`, `/login`, `/admin`)
   - **Backend OpenAPI:** `http://localhost:8000/docs` (`/api/health`, `/api/search`)
