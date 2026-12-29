# Relatório de Entrega — Sprint 2

- **Data:** 2026-12-28
- **Projeto:** Lotus Local Trainer
- **Engine:** Stockfish 17.1 (`/usr/games/stockfish`)
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação & Configuração
- [ADR-0002](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0002-phase-classification-and-stockfish-worker.md) — Classificação de fases monotônica, convenção White-POV/`cp_loss` clampado, cache em `positions` + reuso de `eval_after` e worker assíncrono UCI.
- Atualização de `backend/app/config.py` e `.env.example` com `STOCKFISH_THREADS=2` e `STOCKFISH_HASH_MB=128`.

### Abstração de Engine (`backend/app/services/engine.py`)
- Protocolo `ChessEngine` com duas implementações:
  - `StockfishEngine`: execução assíncrona via `chess.engine.popen_uci`, `Lock` por instância, `Threads=2`, `Hash=128`, `Limit(depth=14, time=0.15s)`.
  - `FakeEngine`: determinística para testes rápidos sem depender do binário Stockfish.
- Helpers puros:
  - `score_to_white_eval` (preserva `mate_in` exato sob ótica das Brancas).
  - `evaluate_terminal_board` (resolve xeque-mate e empate sem chamar UCI).
  - `compute_cp_loss` (*clamp* em `[-1000, +1000]`, sempre `>= 0` sob ótica de quem moveu).

### Classificador de Fases (`backend/app/services/phase_classifier.py`)
- Transição monotônica `opening -> middlegame -> endgame` baseada no estado do tabuleiro:
  - `non_pawn_material` (`N=3, B=3, R=5, Q=9`) e `count_undeveloped_minors`.
  - `is_endgame_board`: sem damas e material `<= 24`, ou material total `<= 18`.
  - `is_opening_board`: `fen_key` presente em `opening_catalog` ou `fullmove <= 12` com damas no tabuleiro, material `>= 48` e desenvolvimento incompleto.

### Worker Assíncrono, Rotas REST & CLI
- `backend/app/services/analysis_worker.py`:
  - `analyze_single_game` com reuso de `eval_after -> eval_before`, cache persistente na tabela `positions`, gravação atômica de `game_moves` e atualização de `games.analysis_status`.
  - `AnalysisQueueWorker` no `lifespan` do FastAPI com `asyncio.Queue`, deduplicação, reset de jogos presos em `'running'` no startup e tratamento isolado de erros.
- `backend/app/schemas/analysis.py` e `backend/app/routers/analysis.py`:
  - `POST /api/analysis/enqueue` (retorna `503` se Stockfish não estiver disponível).
  - `GET /api/analysis/status` (estado em tempo real + contagens por status no SQLite).
- `backend/app/main.py`: versão `0.2.0`, suporte a injeção de `engine` em `create_app`, lifecycle completo do worker.
- `backend/app/cli.py`: novo subcomando `analyze` (`--limit`, `--time-class`, `--game-id`, `--depth`, `--time-limit`, `--force`) e contagem por `analysis_status` no `stats`.

---

## 2. Resultados de Verificação Automatizada

### Testes (`pytest`)
Comando: `backend/.venv/bin/pytest -v backend/tests`
- Resultado: **`15 passed, 1 warning in 0.55s`**
  - `test_analysis_worker.py` (3/3): `compute_cp_loss` (Brancas, Pretas, *clamp* de mate), `analyze_single_game` (reuso + 100% cache hit na 2ª partida idêntica), integração FastAPI (`enqueue` -> `status` -> `done` -> `GET /api/games/{id}` com `moves` e `/api/health` responsivo).
  - `test_phase_classifier.py` (3/3): retenção por `known_opening_fens`, troca precoce de damas/final puro de damas, monotonicidade `opening -> middlegame -> endgame`.
  - `test_db_and_health.py` (3/3), `test_pgn_parser.py` (4/4), `test_sync_service.py` (2/2).

### Lint (`ruff`)
Comando: `backend/.venv/bin/ruff check backend`
- Resultado: **`All checks passed!`** (após trocar `zip(phases, phases[1:])` por `itertools.pairwise(phases)` em `test_phase_classifier.py`).

---

## 3. Verificação Real com Stockfish 17.1

Comando: `backend/.venv/bin/python -m app.cli analyze --limit 5 --time-class rapid`

| Partida | ECO | Plies | Lances Usuário | ACPL | Fases (O / M / E) | Engine Calls | Cache Hits | Tempo |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `#638` | `B01` | 83 | 42 | `46.1` | 20 / 63 / 0 | 84 | 0 | `5.66s` |
| `#637` | `C20` | 117 | 58 | `58.3` | 24 / 74 / 19 | 115 | 3 | `4.99s` |
| `#636` | `C50` | 39 | 20 | `14.6` | 15 / 24 / 0 | 37 | 3 | `3.51s` |
| `#635` | `C23` | 88 | 44 | `92.3` | 20 / 59 / 9 | 86 | 3 | `5.75s` |
| `#634` | `D11` | 36 | 18 | `43.3` | 17 / 19 / 0 | 36 | 1 | `2.91s` |

- **Total:** `5` partidas analisadas em **`22.83s`** (média **`4.57s`/partida**), `engine_calls=358`, `cache_hits=10`.
- **Observação:** o `cache_hits` tende a crescer bastante conforme mais partidas da mesma abertura (`C50`, `B50`, `B20`, etc.) entram no banco.

---

## 4. Prontidão para a Sprint 3
- [x] Stockfish 17.1 operacional via CLI e via worker assíncrono do FastAPI.
- [x] Primeiras 5 partidas reais analisadas com `game_moves` e `positions` populados.
- [ ] **Próximo passo (Sprint 3):** implementar `weakness_report.py`, métricas por fase (Abertura / Meio-jogo / Final), inferência de perfil de jogo, `weakness_snapshots`, rotas `/api/analytics/*` e comando CLI `report`.
- [ ] *(Opcional antes da Sprint 3)*: rodar um lote maior de análises (ex.: `--limit 50 --time-class rapid` ou `blitz`) para um diagnóstico estatisticamente mais rico das partidas de `Drunk_Magnus77`.
