# Relatório de Entrega — Sprint 7 (Gaveta Lateral de Partidas & Relógio `%clk`)

- **Data:** 2026-12-28
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação
- [ADR-0008](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0008-game-review-drawer-and-clock-analytics.md) — arquitetura da gaveta lateral (`GameReviewDrawer`), extração offline de `%clk`/`Termination`, classificação de lances por `ΔWin%` e heurística de `time_management`.

### Backend
- **`backend/app/services/pgn_parser.py`:**
  - `parse_clock_seconds` e `extract_pgn_clocks_and_meta` extraindo `{[%clk ...]}`, `[TimeControl]`, `[WhiteElo]`/`[BlackElo]`, `[Termination]` e tempo gasto por lance (`time_spent_sec`).
- **`backend/app/routers/games.py` & `schemas/games.py`:**
  - `GET /api/games` enriquecido em lote (sem N+1) com `user_outcome`, `opponent`, `user_elo`, `opponent_elo`, `accuracy_pct`, `blunders_count` e `termination`.
  - `GET /api/games/{game_id}` enriquecido com `move_number`, `san`, `best_san`, `refutation_san`, `win_pct_user`, `win_pct_loss`, `judgment`, `clock_left_sec`, `time_spent_sec` e `key_moments`.
- **`backend/app/services/weakness_report.py` & `schemas/analytics.py`:**
  - Bloco `time_management` (`games_with_clocks`, `lost_on_time`, `time_trouble_moves`, `time_trouble_blunders`, `impulsive_blunders`, `avg_blunder_time_sec`).

### Frontend
- **`src/components/GameReviewDrawer.tsx`:** gaveta deslizante global com:
  - **Modo Lista:** partidas analisadas recentes filtradas pelo ritmo global e opcionalmente por ECO.
  - **Modo Revisão:** tabuleiro `chessground` com setas de erro/melhor lance, gráfico `Win%` clicável, navegação `←/→`/`Esc`, botão **Próximo erro (`k/N`)**, relógio e tempo gasto por lance, refutação e atalho **Treinar esta posição**.
- **Integração:** botão **Partidas recentes** na sidebar, linhas ECO clicáveis no Diagnóstico, botão **Ver partida** nos erros do Diagnóstico e no Nível 1 de Aberturas, e faixa compacta **Relógio** no bloco de perfil.

---

## 2. Resultados de Verificação

### Testes (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -v backend/tests`: **`33 passed, 1 warning in 2.27s`** (incluindo os 2 novos testes em `test_game_drawer_and_clocks.py`).
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- Resultado: **`dist/` gerado em `1.93s` com 0 erros** (`index-DHEOL2d6.js` 355.98 kB).

### Smoke Test Real em `data/lotus.db`
- **Rapid (`170/170` com relógio):** `5` derrotas por tempo, `6` erros graves em apuro (`4,0%`), **`73` erros graves impulsivos** (`≤ 3s` com tempo de sobra no relógio!).
- **Blitz (`1196` com relógio):** `267` derrotas por tempo, `179` erros graves em apuro (`7,6%`), **`855` erros graves impulsivos** (média `6,0s` por blunder).
- **Revisão detalhada real (`#2693` vs `Alosza7`):** empate, precisão `87,6%`, `key_moments: [48, 50]` — lance `24 Rab8` (melhor `Rfb8`), permite `Qg4`, `−53,88% Win`, `8:05` no relógio (`9,8s` gastos).

---

## 3. Prontidão para a Sprint 8
- [x] Gaveta lateral e métricas de tempo verificadas.
- [ ] Registrar `ADR-0009` e implementar **Sessão Diária Curada (`15/dia`)**, filtro `ΔWin%` com poda segura de ruído (`streak = 0`), drills de linha completa (`rep_line:<id>`), `POST /api/reviews/focus`, animação do lance adversário e viewport sem scroll.
