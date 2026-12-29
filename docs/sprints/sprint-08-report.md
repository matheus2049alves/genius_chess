# Relatório de Entrega — Sprint 8 (Treino Diário Curado, Linha Completa & Ergonomia)

- **Data:** 2026-12-28
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação
- [ADR-0009](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0009-curated-daily-workout-and-line-trainer.md) — qualificação por `ΔWin%`, poda segura de ruído (`streak = 0`), sessão diária curada (`15/dia`), treino de linha completa (`rep_line:<id>`), foco exato (`POST /api/reviews/focus`) e honestidade SM-2.

### Backend
- **`backend/app/services/srs_service.py`:**
  - Qualificação por `ΔWin%` (`opening >= 12%`, `tactic >= 14%`, `game_blunder >= 15%`, `endgame >= 14%`), descartando ruído trivial em posições já decididas (`win_before >= 92% && win_after >= 85%` ou `win_before <= 8%`).
  - `prune_noisy_untouched_reviews` executado de forma idempotente no startup (`main.py`), removendo apenas ruído não estudado (`streak = 0`) e itens legados `rep:<id>:<ply>` não iniciados.
  - Drills de repertório como linha completa (`rep_line:<repertoire_line_id>` com `line_moves_uci`/`line_moves_san`).
  - `ReviewDrillItem` enriquecido com `game_id`, `ply`, `move_number`, `prev_fen`, `opponent_last_move_uci`, `win_pct_loss`, `refutation_san` e `context_text` corrigido para português com número real do lance.
  - `get_daily_workout_session` (`daily_goal = 15`) priorizando revisões ativas (`streak > 0`), linhas salvas e erros inéditos mais recentes/impactantes filtrados por ritmo.
  - `focus_or_create_drill` garantindo que qualquer atalho **Treinar** abra exatamente a posição clicada.
- **`backend/app/routers/reviews.py` & `schemas/reviews.py`:**
  - Novos endpoints `GET /api/reviews/daily-session` e `POST /api/reviews/focus`.

### Frontend
- **`src/screens/DrillsScreen.tsx`:**
  - Layout compacto em viewport única (sem cabeçalho alto, sem botão manual *"Gerar novos drills"* e sem lista longa com *spoilers* `snake_case`).
  - Animação do último lance do adversário (`prev_fen` → `fen_before` + `lastMove`).
  - Execução completa de variantes do repertório com resposta automática do oponente (`300ms`).
  - Fluxo SM-2 honesto: errar ou revelar bloqueia `Bom`/`Fácil` e oferece avanço direto (`quality = 1`); acertar de primeira habilita `Continuar · Bom [Espaço]` e `1`/`2`/`3` (`Difícil`/`Bom`/`Fácil`).
  - Atalhos de teclado (`D`/`H`, `Espaço`/`Enter`, `1`/`2`/`3`), desativados quando a gaveta está aberta.
- **`src/App.tsx`, `DashboardScreen.tsx`, `OpeningsScreen.tsx`:**
  - Todos os botões **Treinar** (Diagnóstico, Nível 1, Repertório salvo e Gaveta de Partidas) agora acionam `POST /api/reviews/focus` e abrem exatamente a posição ou linha selecionada.
  - Badge discreto da meta diária (`15`) na sidebar em `03 Treino`.

---

## 2. Resultados de Verificação

### Testes (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -v backend/tests`: **`35 passed, 1 warning in 3.06s`** (incluindo os novos testes em `test_daily_workout_and_line_drills.py` e ajuste de `test_srs_service.py` para `rep_line`).
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- Resultado: **`dist/` gerado em `1.84s` com 0 erros** (`index-DephviIi.js` 358.99 kB, `index-DigSpUCM.css` 41.70 kB).

### Smoke Test Real em `data/lotus.db`
- A poda automática no startup manteve apenas drills relevantes (`3.162` itens qualificados, `streak > 0` preservado; ruído trivial sem queda de `Win%` removido).
- **`daily-session` (`rapid`, `daily_goal=15`):** retornou exatamente **`15`** posições recentes e críticas:
  - `game_blunder` lance `24` vs `Alosza7` (`prev_fen=True`, `opp_last=a1g1`, `ref=Qg4`, `−53,88% Win`)
  - `endgame` lance `37` vs `vandana0000` (`prev_fen=True`, `opp_last=f4f5`, `ref=Rb6+`, `−68,45% Win`)
  - `tactic` lance `24` vs `RomikT` (`prev_fen=True`, `opp_last=b7c8`, `ref=R4d7`, `−21,63% Win`)
- **`POST /api/reviews/focus`:** resolveu `rep_line:1` (`B22 — ajuste Nf6`, `SAN: ['Nf6']`).
