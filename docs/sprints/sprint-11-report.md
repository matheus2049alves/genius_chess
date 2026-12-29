# Relatório de Entrega — Sprint 11 (Drills Contextuais, Explicação Local, Alternativas & Crédito em Partida Real)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Commit da Sprint 10
- Commit local `7db4a73` — `feat: Sprint 10 - practical score (selective MultiPV) and hybrid Crushing Lines`.

### Documentação & Banco de Dados
- [ADR-0013](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0013-contextual-explained-drills-alternatives-and-ingame-credit.md) e [docs/README.md](file:///home/matheus/dev/projetos/genius_chess/docs/README.md) atualizados.
- `backend/app/db/schema.sql`: adicionada tabela idempotente `srs_ingame_credits` (`UNIQUE(review_item_id, game_id, ply)`) com índice `idx_srs_ingame_credits_at`.

### Backend
- **`backend/app/services/move_explainer.py`:**
  - Explicador determinístico 100% local (sem LLM externa) via `python-chess` + PV do Stockfish + plano exato do catálogo (`fen_key`).
  - Produz `why_played_failed`, `why_best_works` e até 3 `theme_tags` (`ganho material`, `ataque / xeque`, `ataque / mate`, `segurança do rei`, `desenvolvimento`, `controle central`, `defesa`, `estrutura`, `técnica de final`).
- **`backend/app/services/srs_service.py`, `analysis_worker.py`, `main.py`, `schemas/reviews.py` & `routers/reviews.py`:**
  - **Deduplicação por `fen_key`:** novos erros de `opening_line` usam `ref_id = "pos:<user_color>:<fen_key>"`; `deduplicate_untouched_opening_reviews` migra no startup itens não estudados (`streak = 0`) preservando todo progresso com `streak > 0`.
  - **Contexto completo da linha:** `line_prefix_san` e `line_prefix_uci` extraídos do PGN sob demanda (apenas para os itens retornados na sessão).
  - **Alternativas aceitáveis:** `check_drill_move` + endpoint `POST /api/reviews/{item_id}/check-move` (e integração em `POST /api/reviews/{item_id}/answer`) aceitam lances equivalentes (`cp_loss <= 25` ou `ΔWin% <= 2,0`) sem punir o SM-2 (`quality = 4`).
  - **Crédito automático em partida real:** `credit_reviews_from_game` executa no worker **antes** de `generate_review_items_for_game`, avançando o SM-2 (`quality = 4`) e registrando em `srs_ingame_credits` quando o usuário acerta em nova partida uma posição de `pos:`, `move:` (outra partida) ou `crushing:`.
  - `DailySessionResponse` inclui `recent_ingame_credits` (últimos 30 dias).

### Frontend
- **`src/api/types.ts` & `src/api/client.ts`:** novos campos em `ReviewDrillItem`, `DailySessionResponse`, `ReviewAnswerResponse` e método `api.checkDrillMove`.
- **`src/screens/DrillsScreen.tsx` & `src/styles/app.css`:**
  - Badge discreto de créditos em partidas reais no cabeçalho (`✓ N aplicada(s) em partidas reais`).
  - Mini-trilha clicável de contexto (`line_prefix_uci`) acima do tabuleiro permitindo inspecionar qualquer lance anterior e retornar ao exercício.
  - Validação assíncrona de alternativas aceitáveis ao vivo via `api.checkDrillMove`.
  - Card estruturado **Por quê?** após acertar ou revelar (recorrência, erro, melhor lance e chips temáticos).

---

## 2. Resultados de Verificação

### Testes (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -v backend/tests`: **`51 passed, 1 warning in 6.53s`** (incluindo [test_contextual_drills_and_ingame_credit.py](file:///home/matheus/dev/projetos/genius_chess/backend/tests/test_contextual_drills_and_ingame_credit.py)).
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- Resultado: **`dist/` gerado em 653ms com 0 erros** (`index-CK10Nek4.js` 394.29 kB, `index-DsVcdwKT.css` 53.76 kB).

### Smoke Test Real em `data/lotus.db`
- **Deduplicação (`deduplicate_untouched_opening_reviews`):** executou em **`0.07s`**, consolidando `657` itens `move:<id>` de abertura em **`620` posições únicas `pos:<cor>:<fen_key>`** (total de `review_items`: `3.172 → 3.135`; **`streak > 0`: `5 → 5`, 100% preservado**).
- **`get_daily_workout_session` (10 itens, `rapid`):** **`0.14s`**, com `occurrences_count`, `line_prefix_uci`, `explanation_why_failed`, `explanation_why_best` e `explanation_themes` preenchidos.
- *Refinamentos aplicados após inspeção real:* preservada capitalização de lances de peão (`e6`/`g6`), removida associação imprecisa de `short_plan` por fallback de ECO genérico e incluído `best_san` quando o lance também dá xeque (`Bg3+ mantém o rei adversário sob xeque/pressão.`).
