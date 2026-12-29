# ADR-0019: Active Recall Puro, Bifurcações Intercaladas, SRS Crítico e Sparring de Abertura

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
Nas sprints anteriores o conteúdo estratégico, a árvore em camadas e a auditoria de cobertura ficaram prontos, mas o mecanismo de fixação ainda tinha quatro lacunas pedagógicas:
1. Os 3 botões *"Ou escolha o lance"* trocavam recordação ativa (*active recall*) por reconhecimento passivo.
2. Testar sempre 1 capítulo por vez sabendo o nome da variante não treinava o reconhecimento do gatilho (*interleaving*).
3. O SRS (`trail_sec:<id>`) sempre recomeçava do lance 1 mesmo em variantes profundas (ex.: Bowdler `2.Bc4` ou English Attack `6.Be3`).
4. Faltava praticar a saída de abertura em jogo livre contra um oponente calibrado pela faixa real do usuário.

## Decisão
1. **Active Recall Puro no Teste (`OpeningTestPanel.tsx` + `check-move`):**
   - Remoção definitiva dos 3 botões de múltipla escolha (`test_options_san=[]`).
   - Dicas graduais em 2 estágios (`conceptual_hint` sem vazar o SAN + destaque da peça no tabuleiro), descontando o acerto de primeira.
   - `POST /api/openings/{id}/sections/{section_id}/check-move` consulta cache `positions` / `interactive_engine`: se `cp_loss <= 15` (ou `win_pct_loss <= 1.5` e `cp_loss <= 25`), aceita como alternativa jogável sem registrar erro em `missed_moves` nem acionar `needs_relearn`.
2. **Teste Intercalado de Bifurcações (`GET /api/openings/{id}/mixed-test`):**
   - Sorteia capítulos priorizando `needs_relearn` e capítulos já estudados, posiciona no `critical_ply_offset` **sem revelar o nome da variante**, anima o gatilho do oponente e avalia os lances seguintes no tabuleiro.
3. **SRS a partir do Ponto Crítico (`srs_service.py`):**
   - Em `_resolve_review_item` (`trail_sec:<id>`), avança automaticamente até `critical_ply_offset` no primeiro turno do usuário, preenchendo `line_prefix_san`, `prev_fen` e `opponent_last_move_uci`.
4. **Sparring de Abertura (`opening_sparring.py` + `OpeningSparringPanel.tsx`):**
   - `POST /sparring/opponent-move`: sorteia respostas humanas ponderadas via `LichessExplorerClient` no Elo real do ritmo (`rapid` vs `blitz`), transitando para `engine.analyze_multipv(multipv=3)` ao sair do livro.
   - `POST /sparring/evaluate`: mede até qual *ply* o usuário permaneceu no repertório, avalia a posição de saída (`eval_cp` / `Win%`) e oferece botão **`+ Salvar variante contra X`** se o oponente desviou.

## Consequências
- **Positivas:** fecha todo o ciclo pedagógico (Compreensão → Árvore → Cobertura → Recall Puro → Intercalação → Sparring → SRS → Crédito em partida real).
- **Negativas / Trade-offs:** o Sparring depende de Explorer/engine para máxima riqueza, mas possui fallback local (`positions` / heurística) para operar offline sem erro.

## Alternativas Consideradas
- *Manter múltipla escolha como toggle opcional:* rejeitado por decisão explícita do usuário em favor de recall ativo puro no tabuleiro.