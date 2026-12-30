# ADR 0020 — Quiescência, Análise Livre e Selos de Julgamento em Aberturas

- **Status:** Aceito
- **Data:** 2026-12-30
- **Sprint:** 20

## Contexto

O módulo `03 Aberturas` (após Sprints 16–19) permitia expandir desvios do oponente em novos capítulos (`expand_opening_branch`), mas o loop de expansão utilizava uma contagem fixa de plies (`1 + 6 = 7`), fazendo todo capítulo auto-expandido terminar no lance do oponente e frequentemente no meio de tensões táticas (ex.: dama atacada por `8...Na5`, seguido de `9.Qb5+`). Além disso, `OpeningLearnPanel` era somente-leitura, não oferecia avaliação ao vivo com Stockfish nem exibia os selos de qualidade de lance (`MoveBadge`) já existentes em `02 Partidas`.

## Decisão

1. **Paridade + Quiescência Tática em `repertoire_tree_builder.py`**
   - Todo ramo gerado ou aprofundado por `expand_opening_branch`, `build_hybrid_starter_sections` e `extend_opening_section` só pode parar após um **lance do usuário** (`board.turn != user_color`, salvo fim de partida).
   - Após cumprir `min_additional_plies`, a extensão continua (até `max_additional_plies`) enquanto `_is_tactically_unstable` retornar verdadeiro: rei em xeque, peça não-peão/não-rei do usuário indefesa ou atacada por peça de menor valor, lance forçado no cache do Explorer (`freq_pct >= 75%` e `total >= 20`) ou gap tático (`>= 120 cp`).
   - No loop interno de quiescência, a checagem adicional ao Explorer usa `allow_remote=False` (somente cache local) para evitar latência extra e manter testes determinísticos offline.

2. **Persistência Incremental Sem Destruir Capítulos Existentes**
   - `POST /api/openings/{id}/sections/{sec_id}/extend` aprofunda capítulos existentes preservando `step_notes` antigos e recalculando `total_user_moves`. Capítulos legados terminados em lance do oponente têm a paridade automaticamente restaurada.
   - `POST /api/openings/{id}/sections/{sec_id}/save-continuation` anexa na própria seção quando `from_step_index == len(steps) - 1`, e cria uma nova variante `chapter_source='user_analysis'` quando o usuário ramifica no meio do capítulo, preservando a linha original intacta.

3. **Reúso Direto da Infraestrutura de Análise e Julgamentos de `02 Partidas`**
   - No backend, `get_section_learn_data` carrega avaliações cacheadas da tabela `positions` em 1 única consulta SQL em lote e reutiliza `classify_game_move` (`move_judgment.py`). O bloco que anexa `personal_stats` passa a usar `dataclasses.replace(...)` para preservar todos os metadados do passo.
   - No frontend, `OpeningLearnPanel` reutiliza `variationTree.ts` (estendido com `buildSectionVariationTree`, `getPathFromMainlineAnchor` e `markNodeBook`), `EvalBar`, `MoveBadge` e `POST /api/analysis/position` sob demanda.
   - `patchNodeEval` passa a classificar nós mainline somente quando `judgment === null` ou quando estão marcados como `isBook` com selo `book`, garantindo zero regressão na tela `GamesScreen`.

## Consequências

- **Positivas:**
  - Elimina cortes abruptos no meio de golpes táticos ou no turno do oponente.
  - Experiência unificada entre `02 Partidas` e `03 Aberturas` (mesma `EvalBar`, mesmos selos `MoveBadge`, mesma árvore de subvariantes).
  - Estudo verdadeiramente exploratório: o usuário pode clicar em respostas do Lichess Explorer, testar ideias no tabuleiro e persistir descobertas diretamente no repertório.
- **Trade-offs / Cuidados:**
  - Quando uma posição do capítulo ainda não está na tabela `positions`, a abertura do passo dispara até 2 chamadas locais a `/api/analysis/position` (pai + nó atual) para exibir o delta e o selo correto, protegidas por `AbortController` e cache de falhas (`failedFensRef`) caso o Stockfish esteja indisponível.

## Alternativas Consideradas

- **Apenas aumentar `max_additional_plies` fixo para 10**: rejeitado porque continuaria parando em número ímpar (turno do oponente) ou no meio de xeques/recapturas.
- **Motor separado de análise apenas para Aberturas**: rejeitado por duplicar `variationTree.ts`, `EvalBar`, `MoveBadge` e `POST /api/analysis/position`.
