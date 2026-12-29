# Relatório de Entrega — Sprint 10 (Score Prático com MultiPV Seletivo & *Crushing Lines*)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação & Banco de Dados
- [ADR-0012](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0012-practical-score-multipv-and-crushing-lines.md) e [docs/README.md](file:///home/matheus/dev/projetos/genius_chess/docs/README.md) atualizados.
- `backend/app/db/schema.sql`: adicionada tabela aditiva `crushing_lines` (`UNIQUE(side, trigger_fen_key, opp_blunder_uci)`) com índice `idx_crushing_lines_side_gain`.

### Backend
- **`backend/app/services/engine.py`:**
  - Dataclass `MultiPvCandidate` e método `analyze_multipv(board, multipv=4)` em `ChessEngine`, `StockfishEngine` (via `engine.analyse(..., multipv=...)`) e `FakeEngine` (`multipv_by_fen_key`).
- **`backend/app/services/practical_score.py`:**
  - `smoothed_user_win_pct` e `choose_practical_move`: desempata candidatos a até `<= 30 cp` (ou `<= 2,5 pp ΔWin%`) do `#1` da engine usando win rate humano suavizado no Lichess Explorer (`n >= 30`), com bônus leve para perfil `system` em lances sólidos/frequentes.
- **`backend/app/services/recommender.py`, `schemas/openings.py` & `routers/openings.py`:**
  - `build_opening_recommendations` enriquecido com `explorer_client`, `engine` e `allow_remote_explorer` (mantendo zero tráfego externo por padrão; ativado via `?use_explorer=true`).
  - Nível 1 e Nível 2 agora retornam `practical_win_pct`, `practical_sample_count`, `practical_rating_band`, `practical_move_freq_pct`, `engine_best_san` e `used_practical_override`.
- **`backend/app/services/crushing_lines.py`:**
  - Gerador híbrido de *Crushing Lines* com duas fontes:
    1. **`user_games` (100% offline):** minera erros reais dos oponentes (`is_user_move = 0`) nas aberturas do usuário, calcula frequência real por `trigger_fen_key`, aproveita `positions.pv_uci` / `best_move_uci` cacheado e gera explicação factual em português.
    2. **`lichess_explorer` / `hybrid` (sob demanda):** avalia respostas frequentes (`freq >= 5%`, `n >= 20`) nas posições-semente mais jogadas ou do repertório (orçamento `max_engine_evals = 24`) e constrói linha punitiva guiada de até 6 plies com até 2 defesas alternativas.
  - Novos endpoints: `GET /api/openings/crushing`, `POST /api/openings/crushing/generate` e `DELETE /api/openings/crushing/{line_id}`.
- **`backend/app/services/srs_service.py`, `schemas/reviews.py` & `routers/reviews.py`:**
  - Suporte completo a `ref_id = "crushing:<id>"` (`kind = "opening_line"`), `crushing_line_id` em `POST /api/reviews/focus` e inclusão automática na sessão diária curada.

### Frontend
- **`src/api/types.ts`, `src/api/client.ts` & `src/App.tsx`:** novos tipos, `useExplorer` em `getRecommendations`, CRUD/geração de *crushing lines* e `onFocusCrushingLine`.
- **`src/screens/OpeningsScreen.tsx` & `src/styles/app.css`:**
  - Nível 1 com badge de **score prático** (amostra + faixa + indicação de desempate sobre engine) e botão **Aplicar score prático (Lichess)**.
  - Nova 4ª aba **Golpes (`crushing`)** com botões *Minerar das minhas partidas* e *Minerar + Lichess Explorer*, chips de seleção, tabuleiro com stepper percorrendo `[opp_blunder_uci, ...line_uci]`, fonte, estatísticas, defesas alternativas, **Treinar golpe** e **Remover**.

---

## 2. Resultados de Verificação

### Testes (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -v backend/tests`: **`48 passed, 1 warning`** (incluindo [test_practical_score_and_crushing_lines.py](file:///home/matheus/dev/projetos/genius_chess/backend/tests/test_practical_score_and_crushing_lines.py)).
  - *Bug real corrigido durante os testes:* sinal invertido no cálculo de `win_gain` na Fonte 2 (`cp_to_win_pct(ea_user) - cp_to_win_pct(eb_user)`).
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- Resultado: **`dist/` gerado em 748ms com 0 erros** (`index-Uivqs6JN.js` 391.93 kB, `index-CvWZmuZa.css` 52.07 kB).

### Smoke Test Real em `data/lotus.db` e Stockfish 17
- **`generate_crushing_lines` (offline, 1.417 partidas):** `15` golpes reais minerados e persistidos em **`0.15s`**:
  - `black | A00`: `Qg4? → Nxd3+` (`+72.8% Win`)
  - `black | B22`: `Qe2? → Bxe2` (`+56.5% Win`, ganha dama)
  - `white | C00`: `f5? → Ng3` (`+53.8% Win`)
- **`Stockfish 17 analyze_multipv(3)` na Italiana (`1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5`):** `[('c2c3', 38, None), ('d2d3', 38, None), ('e1g1', 35, None)]`.
- *Observação:* linhas mineradas puramente do cache antigo pré-Sprint 6 podem ter apenas 1 lance na refutação (`best_move_uci` sem `pv_uci`) e ganhos de mate sem clamp (`+10301 cp`); pode ser refinado em polimento futuro.
