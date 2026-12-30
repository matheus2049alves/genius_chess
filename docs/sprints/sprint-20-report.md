# Relatório — Sprint 20: Quiescência, Análise Livre e Selos de Julgamento em Aberturas

**Data:** 2026-12-30  
**Status:** Concluída e verificada

## Resumo das Entregas

1. **Paridade e Quiescência Tática (fim dos cortes "no meio do mar")**
   - Em `backend/app/services/repertoire_tree_builder.py`:
     - `_is_tactically_unstable(...)` detecta xeque, peça não-peão/não-rei do usuário atacada (indefesa ou por peça de menor valor), resposta forçada no cache do Explorer (`freq_pct >= 75%` e `total >= 20`) e gap tático (`>= 120 cp`).
     - `_extend_moves_with_quiescence(...)` garante que linhas geradas/aprofundadas só terminem após um **lance do usuário** (`board.turn != user_color`) e em posição estável (até `max_additional_plies`).
     - `expand_opening_branch` (`max_additional_plies=7` default) e `build_hybrid_starter_sections` passaram a usar quiescência + paridade.
     - `extend_opening_section(...)` (`POST /api/openings/{id}/sections/{sec_id}/extend`): aprofunda capítulos existentes (`+2` lances completos) e corrige automaticamente a paridade de capítulos legados terminados em lance do oponente (como o Capítulo 10 do print).
     - `save_section_continuation(...)` (`POST /api/openings/{id}/sections/{sec_id}/save-continuation`): anexa ao fim do capítulo (`created_new_section=False`) ou ramifica em nova variante `chapter_source='user_analysis'` (`created_new_section=True`) quando o usuário explora a partir do meio da linha.

2. **Selos de Julgamento (`MoveBadge`) e Avaliações nas Seções**
   - Em `backend/app/services/opening_courses.py`:
     - Consulta em lote na tabela `positions` para carregar `eval_cp`, `mate_in`, `best_move_uci` e `pv_uci` da linha inteira em uma única query.
     - Classificação via `classify_game_move` (`move_judgment.py`) e detecção de `is_book_move` (cache do Explorer com `total >= 5` ou capítulo curado até lance 8).
     - Novos campos expostos em `SectionStepItem` / `SectionStepResponse`: `eval_before_cp`, `eval_after_cp`, `mate_before`, `mate_after`, `best_uci`, `best_san`, `pv_uci`, `pv_san`, `after_best_uci`, `after_best_san`, `after_pv_uci`, `after_pv_san`, `judgment` e `is_book_move`.
     - Uso de `dataclasses.replace(...)` ao anexar `personal_stats` para preservar todos os novos campos.

3. **Análise Livre Interativa, Explorer Clicável e `MoveBadge` no Frontend**
   - `frontend/src/utils/variationTree.ts`: adicionados `buildSectionVariationTree`, `getPathFromMainlineAnchor`, `markNodeBook` e suporte a `stepIndex`/`isBook` (com reclassificação segura em `patchNodeEval` sem alterar `GamesScreen.tsx`).
   - `frontend/src/components/openings/OpeningLearnPanel.tsx`:
     - `EvalBar` + `ChessBoard` interativo (arrastar peças, barra de promoção, inversão de tabuleiro `⇅`) com `badge={boardBadge}`.
     - Avaliação ao vivo via `POST /api/analysis/position` (pai + nó quando necessário para delta e selo precisos, com `AbortController` e cache de falhas).
     - Selos `<MoveBadge>` no tabuleiro, inline na notação do capítulo e nas subvariantes, e em pílula no cabeçalho do lance.
     - Continuações do Lichess Explorer clicáveis para testar no tabuleiro imediatamente em modo análise livre (marcadas como `Teórico` quando `total_games >= 5`).
     - Ações `+ Aprofundar (+2 lances)`, `Salvar no capítulo` / `Salvar como nova variante`, `↩ Capítulo (Esc)` e `Limpar análise`.
   - `frontend/src/screens/OpeningsScreen.tsx`, `frontend/src/api/client.ts`, `frontend/src/api/types.ts` e `frontend/src/styles/app.css`.

## Arquivos Principais

- Backend:
  - `backend/app/services/repertoire_tree_builder.py`
  - `backend/app/services/opening_courses.py`
  - `backend/app/schemas/openings.py`
  - `backend/app/routers/openings.py`
  - `backend/tests/test_opening_quiescence_extend_and_judgments.py`
- Frontend:
  - `frontend/src/api/types.ts`
  - `frontend/src/api/client.ts`
  - `frontend/src/utils/variationTree.ts`
  - `frontend/src/components/openings/OpeningLearnPanel.tsx`
  - `frontend/src/screens/OpeningsScreen.tsx`
  - `frontend/src/styles/app.css`
- Documentação:
  - `docs/plans/06-sprint-20-openings-analysis-quiescence-badges.md`
  - `docs/adr/0020-openings-quiescence-free-analysis-and-move-judgments.md`
  - `docs/sprints/sprint-20-report.md`
  - `docs/README.md`

## Verificação

- **Pytest (suite completa antes do ajuste `B009`):** `75 passed, 1 warning in 17.79s` (71 existentes + 4 novos da Sprint 20).
- **Ruff:** `All checks passed!` (após corrigir 2 avisos `B009` de `getattr` em `repertoire_tree_builder.py`).
- **Frontend build (`tsc -b && vite build`):** `✓ built in 778ms`, 0 erros.
- **Aviso não-bloqueante mantido:** importação dinâmica de `chess.js` em `OpeningMixedTestPanel.tsx` (pré-existente).

## Checklist de Prontidão

- [x] Regressão do print coberta (`5...d5 ... 8...Na5` não para no oponente nem no xeque `9.Qb5+`).
- [x] Paridade validada para Brancas e Pretas em `expand_opening_branch` e `build_hybrid_starter_sections`.
- [x] Endpoints `/extend` e `/save-continuation` testados (fim do capítulo, ramificação e lance ilegal `400`).
- [x] Julgamentos (`best`, `blunder`, `great`) e avaliações expostos em `GET /api/openings/{id}/sections/{sec_id}`.
- [x] Frontend compilado sem erros com `EvalBar`, `MoveBadge` e análise livre interativa.
