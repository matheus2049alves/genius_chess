# Relatório de Entrega — Sprint 0 & Sprint 1

- **Data:** 2026-12-28
- **Projeto:** Lotus Local Trainer
- **Conta Chess.com validada:** `Drunk_Magnus77`
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Sprint 0 — Fundação, Documentação, Ambiente & SQLite
- **Documentação de engenharia (`docs/`):**
  - `docs/README.md` — índice e fluxo de engenharia (`plans/`, `adr/`, `sprints/`).
  - `docs/plans/00-master-sprint-plan.md` — plano mestre aprovado das Sprints 0 a 5, detalhado por fases.
  - `docs/adr/0000-template.md` — template padrão para novos ADRs.
  - `docs/adr/0001-local-stack-and-database-schema.md` — decisão da stack local e esquema SQLite de 7 tabelas.
- **Estrutura e configuração do repositório:**
  - `.gitignore`, `.env.example`, `data/.gitkeep`, `frontend/.gitkeep`, `backend/pyproject.toml`.
  - Ambiente virtual Python criado em `backend/.venv` (Python `3.14.4`) com instalação editável `lotus-local-trainer-backend[dev]`.
- **Banco de dados SQLite (`backend/app/db/`):**
  - `schema.sql` com as 7 tabelas (`games`, `game_moves`, `positions`, `repertoire_lines`, `review_items`, `opening_catalog`, `weakness_snapshots`), constraints `UNIQUE`/`CHECK`/`FOREIGN KEY` e índices.
  - `database.py` com inicialização idempotente, `PRAGMA journal_mode=WAL` e `PRAGMA foreign_keys=ON`.
- **Esqueleto FastAPI (`backend/app/main.py` & `config.py`):**
  - `lifespan` gerenciando inicialização do banco e `httpx.AsyncClient` compartilhado.
  - `CORSMiddleware` restrito a `http://localhost:8080` e `http://127.0.0.1:8080`.
  - `GET /api/health` reportando status do banco, total de partidas e disponibilidade do Stockfish (`false` até a Sprint 2).

### Sprint 1 — Integração Chess.com, Parser PGN, Sync Idempotente & CLI
- **Cliente Chess.com (`backend/app/services/chesscom_client.py`):**
  - `get_archives(username)` e `get_monthly_games(archive_url)` usando `User-Agent` descritivo (`LotusLocalTrainer/0.1 (user: Drunk_Magnus77)`).
  - Tratamento de `404`, retry com backoff exponencial em `429`/`5xx` e respeito a `Retry-After`.
- **Parser PGN (`backend/app/services/pgn_parser.py`):**
  - `normalize_fen_key(board)` normalizando para os 4 primeiros campos do FEN (agrupamento de transposições).
  - `extract_opening_name`, `extract_user_outcome` e `parse_chesscom_game` validando PGN via `python-chess`.
- **Serviço de sincronização (`backend/app/services/sync_service.py`):**
  - Filtro obrigatório `rules == "chess"` e ritmos padrão `("rapid", "blitz")`.
  - Inserção idempotente com `INSERT OR IGNORE INTO games` em `UNIQUE(source, external_id)`.
- **Rotas REST & CLI:**
  - `POST /api/sync`, `GET /api/games`, `GET /api/games/{game_id}`.
  - CLI `python -m app.cli` com subcomandos `init-db`, `sync` e `stats`.

---

## 2. Resultados de Verificação Automatizada

### Testes (`pytest`)
Comando: `backend/.venv/bin/pytest -v backend/tests`
- Resultado: **`9 passed, 1 warning in 0.46s`**
  - `test_db_and_health.py` (3/3): criação das 7 tabelas, constraints `UNIQUE`/FK, `/api/health` e CORS (`http://localhost:8080` permitido; `http://evil.example` bloqueado).
  - `test_pgn_parser.py` (4/4): agrupamento de transposições por `fen_key`, extração de abertura/resultado, parsing Brancas/Pretas e rejeição de PGN inválido/sem relação.
  - `test_sync_service.py` (2/2): envio do `User-Agent`, filtragem de `bullet`/`chess960`/inválidas, idempotência na 2ª execução e endpoints `/api/sync`, `/api/games` e `/api/games/{id}`.
- Observação: o único aviso vem de dentro da biblioteca `chess/engine.py:54` (`asyncio.DefaultEventLoopPolicy` depreciado no Python 3.16), sem impacto funcional.

### Lint (`ruff`)
Comando: `backend/.venv/bin/ruff check backend`
- Resultado: **`All checks passed!`**

---

## 3. Smoke Test Real — Chess.com (`Drunk_Magnus77`)

Comando: `backend/.venv/bin/python -m app.cli sync --username Drunk_Magnus77 --months 6`

| Execução | Arquivos Mensais | Obtidas | Novas Inseridas | Já Existentes | Filtradas | Inválidas |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **1ª execução** | `6/34` | `1588` | **`638`** | `0` | `946` | `4` |
| **2ª execução** | `6/34` | `1588` | **`0`** | **`638`** | `946` | `4` |

**Idempotência confirmada:** zero duplicatas inseridas na 2ª execução.

### Estatísticas do banco local (`python -m app.cli stats`)
- **Total de partidas (`data/lotus.db`):** `638`
- **Por ritmo:** `blitz: 506`, `rapid: 132`
- **Por cor:** `black: 320`, `white: 318`
- **Top 10 aberturas (ECO):**
  1. `C50` (34) — Italian Game
  2. `B50` (20) — Sicilian Defense
  3. `B20` (18) — Sicilian Defense Bowdler Attack
  4. `B40` (15) — Sicilian Defense French Variation
  5. `B01` (14) — Scandinavian Defense Mieses Kotrc Variation
  6. `B30` (13) — Sicilian Defense Old Sicilian Variation
  7. `B20` (12) — Sicilian Defense
  8. `B22` (12) — Alapin Sicilian Defense
  9. `C41` (12) — Philidor Defense
  10. `A00` (11) — Van t Kruijs Opening

*(Nota: se quiser importar todo o histórico de 34 arquivos mensais, basta executar `sync --months 0`.)*

---

## 4. Prontidão para a Sprint 2
- [x] `data/lotus.db` populado com 638 partidas reais (`analysis_status = 'pending'`).
- [x] Tabela `game_moves` e tabela `positions` prontas para receber avaliações e cache por `fen_key`.
- [ ] **Pendente para iniciar a Sprint 2:** instalar o pacote `stockfish` (`sudo apt update && sudo apt install -y stockfish`) ou definir `STOCKFISH_PATH` no `.env`.
- [ ] Implementar `engine.py` (`ChessEngine`, `StockfishEngine`, `FakeEngine`), `phase_classifier.py`, `analysis_worker.py` e rotas `/api/analysis/*`.
