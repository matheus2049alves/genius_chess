# ADR-0013: Drills Contextuais, Explicação Local Estruturada, Alternativas Aceitáveis e Crédito em Partida Real

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
As três críticas mais recorrentes ao Lotus Chess documentadas na pesquisa são:
1. Flashcards secos sem o contexto da linha que levou até a posição.
2. Memorização cega sem explicação factual do "porquê" (ameaça, refutação e plano).
3. Rigidez na avaliação de respostas (rejeitar lances igualmente fortes) e desconexão entre treino e acerto posterior em partidas reais.

Além disso, no Genius Chess os drills de abertura ainda eram criados por ocorrência (`move:<id>`), duplicando erros repetidos na mesma posição normalizada (`fen_key`).

## Decisão
1. **Contexto completo da linha (`line_prefix_san` / `line_prefix_uci`):**
   - Ao resolver itens da sessão diária ou de foco (`<= 15` itens), extrair do PGN a sequência exata até a posição do exercício e exibi-la como mini-trilha clicável acima do tabuleiro em `DrillsScreen`.
2. **Explicador determinístico 100% local (`move_explainer.py`):**
   - Sem dependência de LLM externa: combina `python-chess`, PV do Stockfish (`best_pv_uci` / `refutation_pv_uci`) e `opening_catalog.short_plan` para gerar em português: `why_played_failed`, `why_best_works` e até 3 `theme_tags`.
3. **Alternativas aceitáveis (`POST /api/reviews/{item_id}/check-move`):**
   - Quando o usuário joga um lance diferente de `best_uci`, checa primeiro `positions` cache e, se ausente, o `interactive_engine`. Se `cp_loss <= 25` ou `ΔWin% <= 2,0`, aceita sem punir o SM-2 (`quality = 4`) e exibe o plano principal para comparação.
4. **Deduplicação por `fen_key` (`pos:<user_color>:<fen_key>`):**
   - Novos drills de `opening_line` passam a usar `ref_id = 'pos:<user_color>:<fen_key>'`.
   - `deduplicate_untouched_opening_reviews` migra no startup apenas itens de abertura não estudados (`streak = 0`), preservando integralmente todo progresso com `streak > 0`.
5. **Crédito automático em partida real (`srs_ingame_credits`):**
   - Tabela SQLite aditiva registrando `(review_item_id, game_id, ply)` de forma idempotente.
   - Em `AnalysisQueueWorker._worker_loop`, `credit_reviews_from_game` roda **antes** de `generate_review_items_for_game`: se o usuário acertou (`played_uci == best_uci`, `cp_loss <= 25` ou `ΔWin% <= 2,0`) uma posição de `review_items` em outra partida, o card avança no SM-2 (`quality = 4`).

## Consequências
- **Positivas:** elimina memorização cega, remove duplicatas de abertura no backlog, reduz frustração com lances equivalentes e fecha o ciclo *partida real → diagnóstico → treino → partida real*.
- **Negativas / Trade-offs:** explicações determinísticas são mais diretas/factuais que comentários de um GM humano, mas são instantâneas, offline e zero-custo.

## Alternativas Consideradas
- **Usar LLM para explicar lances:** descartado para preservar operação 100% local, sem custo por chamada e sem alucinações táticas.
- **Deduplicar todas as fases (meio-jogo/final) por FEN:** descartado porque transposições exatas em meio-jogo/final são raras e o valor principal está na abertura.
