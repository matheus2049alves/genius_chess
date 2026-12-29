# ADR-0003: Métricas de Fraquezas por Fase e Inferência de Perfil

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
Com partidas reais analisadas pelo Stockfish 17.1 (`game_moves` e `positions` populados na Sprint 2), precisamos consolidar os dados em métricas acionáveis separadas por **abertura**, **meio-jogo** e **final**, além de inferir um perfil de jogo transparente para alimentar o recomendador de aberturas da Sprint 4.

## Decisão
1. **Escopo padrão das análises:**
   - Considera exclusivamente partidas com `analysis_status = 'done'`.
   - Filtra por padrão `time_classes = ("rapid", "blitz")`, evitando distorções de `bullet` no diagnóstico principal.
2. **Conversão de perspectiva (POV):**
   - As avaliações persistidas em `game_moves` estão sob a **ótica das Brancas**.
   - Todas as métricas de fraqueza convertem para a **ótica do usuário** (`+eval` se `user_color == 'white'`, `-eval` se `user_color == 'black'`).
3. **Métricas e limiares por fase:**
   - **Abertura:**
     - Erro precoce: lance do usuário em `opening` com `cp_loss >= 120`.
     - Avaliação média ao sair da abertura (`avg_exit_eval_cp`): avaliação após o último lance da fase `opening`, clampada em `[-1000, +1000]`.
     - Agrupamento por `(eco, user_color)` com `score_pct = (W + 0.5 * D) / N`.
   - **Meio-jogo:**
     - **ACPL** dos lances do usuário em `middlegame`.
     - **Blunder tático:** `cp_loss >= 200`.
     - **Chance perdida:** `user_eval_before >= +200 cp` e `cp_loss >= 150`.
     - **ACPL com damas no tabuleiro:** subconjunto onde `'Q'` e `'q'` aparecem simultaneamente no posicionamento de peças do `fen_before`.
   - **Final:**
     - **Taxa de conversão:** entre partidas que atingiram `endgame` com avaliação do usuário `>= +150 cp`, fração que terminou em vitória (`converted_wins / winning_endgames`).
     - **Taxa de defesa:** entre partidas em `endgame` com avaliação `<= -150 cp`, fração salva com empate ou vitória (`saved_endgames / inferior_endgames`).
4. **Inferência de perfil explicável (`infer_player_profile`):**
   - Regras determinísticas em ordem de prioridade: `system` (blunders altos ou ACPL >= 75), `solid` (ACPL <= 50 e boa conversão >= 65%, ou ACPL <= 55), `dynamic` (bom desempenho com damas no tabuleiro), `balanced` (demais casos).
   - Níveis de confiança explícitos pela amostra: `low` (`< 10`), `medium` (`10–29`), `high` (`>= 30`).
   - Sempre retorna `reasons` citando os números exatos usados no diagnóstico.
5. **Histórico (`weakness_snapshots`):**
   - Salva 1 linha consolidada por fase (`opening`, `middlegame`, `endgame`, com `eco = NULL`) mais linhas por `(eco, user_color)` na abertura quando `games_count >= 2`.

## Consequências
- **Positivas:** diagnóstico reproduzível, explicável e diretamente compatível com o recomendador em 3 níveis da Sprint 4; histórico temporal pronto para gráficos de evolução na UI.
- **Negativas / Trade-offs:** amostras pequenas (`< 10` partidas) recebem `confidence = "low"` e podem oscilar bastante até que mais partidas sejam analisadas.

## Alternativas Consideradas
- **Modelo opaco / clustering ML:** descartado por falta de explicabilidade e necessidade de grande volume de partidas por jogador no MVP local.
