# Plano — Sprint 20: Quiescência, Análise Livre e Selos de Julgamento em Aberturas

## Contexto

Após o teste prático das Sprints 16–19 na aba `03 Aberturas`, foram identificados três problemas concretos de experiência de estudo (evidenciados pelo capítulo auto-expandido `Resposta contra 5…d5`: `5...d5 6.exd5 Nxd5 7.Qb3 Be6 8.Qxb7 Na5`):

1. **Parada abrupta "no meio do mar"**: `expand_opening_branch` começava com 1 ply do oponente e somava `max_additional_plies = 6`, gerando **sempre 7 plies** — terminando invariavelmente no lance do oponente e no meio de crises táticas (ex.: dama atacada por `8...Na5`, xeque `9.Qb5+`).
2. **Falta de análise livre interativa**: o estudante não conseguia arrastar peças ou clicar em continuações do Lichess Explorer (ex.: `Qb5+`) para avaliar por conta própria com `EvalBar` e Stockfish ao vivo (`POST /api/analysis/position`), nem salvar a continuação explorada no capítulo.
3. **Ausência de selos de julgamento (`MoveBadge`)**: o módulo de aberturas não reutilizava os selos já existentes em `02 Partidas` (*Teórico*, *Brilhante*, *Grande lance*, *Melhor*, *Excelente*, *Bom*, *Imprecisão*, *Erro*, *Chance perdida*, *Capivarada*).

## Escopo

1. **Quiescência & Paridade no Backend (`repertoire_tree_builder.py`)**
   - `_is_tactically_unstable(...)`: detecta xeque, peças não-peão/não-rei do usuário atacadas (indefesas ou por peça de menor valor), resposta teórica forçada (`>= 75%`, `total >= 20`) e lance único tático (`gap >= 120 cp`).
   - `_extend_moves_with_quiescence(...)`: garante término sempre em **lance do usuário** (paridade) e estende além do mínimo enquanto a posição for taticamente instável.
   - `expand_opening_branch` (`max_additional_plies=7` default) e `build_hybrid_starter_sections` atualizados para usar quiescência e paridade.
   - `extend_opening_section` (`POST /api/openings/{id}/sections/{sec_id}/extend`): aprofunda capítulos existentes (`+2` lances completos, corrigindo paridade de capítulos legados).
   - `save_section_continuation` (`POST /api/openings/{id}/sections/{sec_id}/save-continuation`): anexa no fim do capítulo (`created_new_section=False`) ou ramifica em nova variante sem sobrescrever a linha original (`created_new_section=True`).
2. **Julgamentos e Avaliações (`opening_courses.py`, `schemas/openings.py`)**
   - Consulta em lote na tabela `positions` para os FENs da seção.
   - Classificação via `classify_game_move` (`move_judgment.py`) + detecção `is_book_move` (cache do Explorer com `total >= 5` ou capítulo curado até lance 8).
   - Exposição de `eval_before_cp`, `eval_after_cp`, `mate_before`, `mate_after`, `best_uci/san`, `pv_uci/san`, `after_best_uci/san`, `after_pv_uci/san`, `judgment` e `is_book_move` em `SectionStepResponse`.
3. **Análise Livre, Explorer Clicável e `MoveBadge` no Frontend (`variationTree.ts`, `OpeningLearnPanel.tsx`, `OpeningsScreen.tsx`, `app.css`)**
   - `buildSectionVariationTree`, `getPathFromMainlineAnchor` e `markNodeBook` em `variationTree.ts`.
   - `EvalBar` + `ChessBoard` interativo (arrastar peças, promoção, inversão de tabuleiro) e `badge={boardBadge}`.
   - Avaliação sob demanda via `POST /api/analysis/position` (pai antes do nó quando necessário para delta e selo exato).
   - Continuações do Lichess Explorer clicáveis para explorar diretamente no tabuleiro em análise livre.
   - Botões `+ Aprofundar (+2 lances)`, `Salvar no capítulo` / `Salvar como nova variante`, `↩ Capítulo (Esc)` e `Limpar análise`.
   - Selos `<MoveBadge>` inline na notação e nas subvariantes, em pílula no cabeçalho do lance e no destino da peça no tabuleiro.
