# Plano de Evolução — Genius Chess (Sprints 6 a 8)

- **Data:** 2026-12-28
- **Objetivo:** Evoluir o **Genius Chess** de um extrator passivo de estatísticas em centipawns para um **treinador ativo de evolução enxadrística**, preservando 100% da arquitetura local (`FastAPI` + `SQLite` + `Stockfish` + `React/Chessground`).

## Visão Geral das Sprints

| Sprint | Foco Principal | Entregáveis Principais |
| :--- | :--- | :--- |
| **Sprint 6** | Precisão (`Win%`), Refutação (`PV`) & Limpeza de UX | `positions.pv_uci`, `cp_to_win_pct`/`move_accuracy_pct`, refutação via cache, correção ECO guarda-chuva (`A00`, `B00`, `D00`, `C00`, `C20`), faixas de lance (`1–10`..`41+`), ritmo global (`Rapid`/`Blitz`) e Sync/Stockfish na sidebar |
| **Sprint 7** | Gaveta Lateral de Partidas & Gestão de Tempo (`%clk`) | Extrator offline de `%clk` e `Termination`, enriquecimento de `/api/games` e `/api/games/{id}` (`key_moments`, `judgment`, `san`, `refutation_san`), bloco `time_management` e `GameReviewDrawer` deslizante |
| **Sprint 8** | Treino Diário Curado (`15/dia`) & Linhas Completas | Qualificação de drills por `ΔWin%`, poda segura de ruído (`streak = 0`), `GET /api/reviews/daily-session`, `POST /api/reviews/focus`, drills multi-lance de repertório (`rep_line:<id>`), animação do lance adversário e viewport sem scroll |

## Reaproveitamento do Banco Atual (`data/lotus.db`)
- Migração SQLite estritamente aditiva e idempotente (`ALTER TABLE positions ADD COLUMN pv_uci TEXT`).
- Refutações do adversário já existem no cache `positions` para a posição pós-erro (`board_after`).
- Tempos `%clk` e motivos de término (`Termination`) são extraídos offline de `games.pgn_raw`.
- Drills antigos já estudados (`streak > 0`) são integralmente preservados durante a limpeza de ruído.

## Fluxo de Engenharia por Sprint
1. Registrar o ADR correspondente antes da implementação (`ADR-0007`, `ADR-0008`, `ADR-0009`).
2. Implementar backend e frontend com compatibilidade retroativa dos testes existentes.
3. Executar `pytest -v backend/tests`, `ruff check backend`, `npm run build` e validação real em `data/lotus.db`.
4. Publicar relatório de entrega em `docs/sprints/sprint-0X-report.md`.
