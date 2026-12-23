# ViSearch Web Application (Member #4)

Full-stack web interface and evaluation service for **ViSearch** (Vietnamese Document Search Engine with Inverted Index):

- **Frontend (`./frontend`):** SvelteKit 3 + Svelte 5 + Svelte Flow AST Query Tree Visualizer + optional **Vietnamese / English (`VI` / `EN`)** display language + **Dark / Light mode** + BetterAuth (GitHub OAuth enforcing `trr-vju-visearch` owner role).
- **Backend (`./backend`):** FastAPI + SQLite (`WAL` mode, metadata/logs/evaluation only — no FTS5) + thin route adapters integrating the external core search engine (`visearch-dev`) + standalone IR evaluation & Pyserini/Lucene benchmark scripts.
- **Deployment (`docker-compose.yml`):** Multi-container Docker Compose stack mounting shared SQLite storage at `../shared/sqlite:/app/data`.

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` (or configure `frontend/.env`) with `BETTER_AUTH_SECRET`, `GITHUB_CLIENT_ID`, and `GITHUB_CLIENT_SECRET`.
2. Start both services:
   ```bash
   docker compose up --build
   ```
3. Access:
   - **Frontend UI:** `http://localhost:3000` (`/`, `/query-tree`, `/login`, `/admin`)
   - **Backend OpenAPI:** `http://localhost:8000/docs` (`/api/health`, `/api/search`)
