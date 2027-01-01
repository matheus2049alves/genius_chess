# AGENTS.md — Genius Chess (Lotus Local Trainer)

## Overview & Stack
Local personal chess study web app that imports Chess.com games, analyzes them with a local Stockfish engine, enriches positions with Lichess Opening Explorer data (cached in SQLite), and provides weakness diagnostics, opening courses/sparring, and spaced-repetition (SRS) drills.

- **Backend:** Python 3.12+ (FastAPI, Uvicorn, `aiosqlite`, `httpx`, `python-chess`, `pydantic-settings`), local Stockfish binary (`/usr/games/stockfish`), SQLite database at `data/lotus.db`.
- **Frontend:** React 19, TypeScript, Vite (port `8080`, strict), `chess.js`, `chessground`.

## Repository Map
- `backend/app/routers/` — HTTP routes (`sync`, `games`, `analysis`, `analytics`, `openings`, `reviews`).
- `backend/app/services/` — Core domain logic (Stockfish worker, opening classification/courses/structures/sparring, hybrid repertoire tree with quiescence, coverage audit, crushing lines, SRS & `review_logs`).
- `backend/app/schemas/` — Pydantic request/response models.
- `backend/app/db/` — `schema.sql` and `database.py` (connection helper + additive migrations).
- `backend/app/data/` — Curated JSON catalogs (openings, book positions, trails, pawn structures).
- `backend/tests/` — Async pytest suite covering services and API routes.
- `frontend/src/screens/` — 4 main views: `DashboardScreen`, `GamesScreen`, `OpeningsScreen`, `DrillsScreen`.
- `frontend/src/components/` — Shared UI (`ChessBoard`, `EvalBar`, `MoveBadge`, `ChessMove`, `NotationContext`, `PromotionBar`, charts) and `components/openings/` subpanels.
- `frontend/src/api/` — Typed API client (`client.ts`, `types.ts`).
- `frontend/src/utils/` — `chessHelpers.ts`, `chessNotation.ts`, `variationTree.ts`.
- `frontend/src/styles/` — Global design tokens (`tokens.css`), board theme (`chessground-theme.css`), and styles (`app.css`).
- `Dockerfile`, `fly.toml`, `deploy/entrypoint.sh` — Single-container Fly.io deployment (FastAPI serving built SPA + Stockfish + `/data/lotus.db` volume).
- `docs/adr/`, `docs/sprints/`, `docs/plans/` — Architecture decisions and sprint history.

> Note: `CONTEXT.md` is the original MVP brief. For current architecture and recent behavior, check `docs/adr/` and `docs/sprints/` (latest commits/reports) plus the code directly.

## Commands
- **Backend dev server:** `backend/.venv/bin/uvicorn app.main:app --app-dir backend --reload --port 8000`
- **Backend tests:** `backend/.venv/bin/pytest backend/tests`
- **Backend lint:** `backend/.venv/bin/ruff check backend`
- **Frontend dev server (`http://localhost:8080`):** `npm --prefix frontend run dev`
- **Frontend typecheck + build:** `npm --prefix frontend run build` (`tsc -b && vite build`)
- **Fly.io manual deploy:** `fly deploy --ha=false` (always include `--ha=false`).

If `npm` is missing from `PATH` in a non-interactive shell, prepend `~/.nvm/versions/node/<version>/bin` to `PATH`.

## Conventions & Invariants
- **Language & Git:** UI copy and user-facing strings are in **PT-BR**. Write commit messages in English using conventional commits (`feat:`, `fix:`, `refactor:`). Never run `git commit` or `git push` unless explicitly requested.
- **Chess Notation:** Always render moves and chess prose through `<ChessMove>`, `<ChessLine>`, and `<RichChessText>` (`frontend/src/components/ChessMove.tsx`) so the global `Ícones` / `PT` / `EN` mode (`NotationContext`) is respected.
- **No `scrollIntoView()` in move lists:** To keep the active move visible inside scrollable move boxes without scrolling the whole page, adjust only `container.scrollTop` using `getBoundingClientRect()` (see `GamesScreen.tsx`, `OpeningLearnPanel.tsx`, `OpeningIdeasPanel.tsx`, and `DrillsScreen.tsx`).
- **`chessground` Resize Handling:** Any layout change that alters the board container width without resizing the browser window (e.g., collapsing the sidebar) must dispatch `window.dispatchEvent(new Event("resize"))` after the CSS transition so `chessground` recalculates its bounds.
- **Additive SQLite Migrations:** Keep schema updates strictly additive using `CREATE TABLE IF NOT EXISTS` in `backend/app/db/schema.sql` and `PRAGMA table_info` + `ALTER TABLE ADD COLUMN` in `backend/app/db/database.py`. Never delete or recreate `data/lotus.db`.
- **Dates & Timezones:** Daily progress counters (e.g., `review_logs.reviewed_date` in `srs_service.py`) use the **local date** (`datetime.now().astimezone().date().isoformat()`). Event timestamps (`*_at`) remain UTC ISO-8601 (`...Z`).
- **Shared CSS:** `frontend/src/styles/app.css` is global; classes like `.notation`, `.step-controls`, `.board-cap`, and `.learn-grid` are shared across screens. Add scoped modifier classes instead of mutating shared base rules.
- **Fly.io Production Invariants:** Always deploy manually with `fly deploy --ha=false` — never allow HA/multiple machines or extra volumes (breaks local SQLite and exceeds the $5/mo allowance). Keep `fly.toml` pinned to `iad`, `512mb` RAM (+ `swap_size_mb = 512`), `3gb` volume, `STOCKFISH_SHARED_ENGINE=true`, `STOCKFISH_HASH_MB=32`, and `AUTO_ANALYZE_* = "false"` so `auto_stop_machines` sleeps cleanly; keep `APP_AUTH_PASSWORD` and `LICHESS_API_TOKEN` exclusively in Fly secrets (never in `fly.toml`). Never run `fly deploy` unless explicitly requested.
- **Known Non-Blocking Warnings:**
  - `pytest` (Python 3.14): `DeprecationWarning` for `asyncio.DefaultEventLoopPolicy` in `chess/engine.py`.
  - `vite build`: dynamic import warning for `chess.js` in `OpeningMixedTestPanel.tsx`.
