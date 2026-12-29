# ADR-0001: Stack Local e Esquema Inicial SQLite

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
O **Lotus Local Trainer** é uma aplicação local para estudo pessoal de xadrez no Ubuntu Linux (navegador Microsoft Edge em `http://localhost:8080`), integrada à API pública do Chess.com, com análise por engine Stockfish e zero necessidade de nuvem, contas ou autenticação no MVP.

## Decisão
1. **Backend:** Python 3.12+ com **FastAPI**, **Uvicorn**, **`httpx`** (`AsyncClient` reutilizado via `lifespan`), **`python-chess`** e **`aiosqlite`**.
2. **Banco de dados:** **SQLite** em arquivo único (`data/lotus.db`) com `PRAGMA journal_mode=WAL` e `PRAGMA foreign_keys=ON`.
3. **Esquema de 7 tabelas:**
   - `games` — partidas importadas com `UNIQUE(source, external_id)` para sincronização idempotente e colunas de controle do worker (`analysis_status`, `analyzed_at`, `opening_name`).
   - `game_moves` — lances individuais classificados por fase (`opening`, `middlegame`, `endgame`), avaliações e `cp_loss`, com `UNIQUE(game_id, ply)` e `ON DELETE CASCADE`.
   - `positions` — cache por `fen_key` normalizada (4 primeiros campos do FEN) para agrupar transposições e evitar chamadas repetidas ao Stockfish.
   - `repertoire_lines` — linhas salvas pelo usuário.
   - `review_items` — fila SRS (`opening_line`, `tactic`, `game_blunder`, `endgame`) com `UNIQUE(kind, ref_id)`.
   - `opening_catalog` — catálogo ECO para classificação de abertura e recomendador em 3 níveis (`UNIQUE(side, root_moves_uci)`).
   - `weakness_snapshots` — registro histórico de métricas por fase/ECO/cor.
4. **Engine:** Abstração `ChessEngine` desacoplada para permitir testes sem Stockfish (`FakeEngine`) e execução assíncrona do Stockfish local na Sprint 2.
5. **Frontend (Sprint 5):** Vite + React + TypeScript + `chess.js` + `chessground` em `localhost:8080`, com CORS restrito a `http://localhost:8080` e `http://127.0.0.1:8080`.

## Consequências
- **Positivas:** instalação mínima, zero infraestrutura externa, cache natural de transposições e backup trivial (um único arquivo `.db`).
- **Negativas / Trade-offs:** SQLite não é voltado a múltiplos usuários concorrentes escrevendo simultaneamente (aceitável pois o MVP é estritamente single-user local).

## Alternativas Consideradas
- **PostgreSQL + Docker:** descartado por adicionar complexidade operacional desnecessária ao MVP local.
- **Armazenar apenas PGN e recalcular tudo em memória:** descartado pois impossibilita cache incremental de avaliações do Stockfish e consultas rápidas para o recomendador e SRS.
