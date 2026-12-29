# ADR-0014: Guardas de Amostra, Sistemas do Jogador e Deduplicação de Recomendações

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
Antes do redesenho da aba **03 Aberturas**, quatro problemas de qualidade de dados comprometiam a confiabilidade das recomendações e do repertório:
1. O Nível 1 aceitava ocorrências únicas (`n=1` com perda `>= 120 cp`) e o Nível 2 aceitava `games_count >= 2` com score bruto, inflando ruído estatístico.
2. O Nível 2 não exibia nem filtrava o ganho estimado comparando corretamente `variante_sugerida - atual` sobre score com shrinkage bayesiano.
3. O repertório era agrupado por ECO/nome do PGN, fragmentando a mesma abertura em dezenas de variantes do oponente (ex.: Siciliana dividida em Bowdler, Alapin, Fechada, Smith-Morra) ou rotulando desvios bizarros do adversário como abertura do usuário (ex.: `French Defense 2...Qg5 3.Nxg5`).
4. Posições já cobertas em `crushing_lines` podiam aparecer simultaneamente em `level1_move_adjustments`.

## Decisão
1. **Guarda de amostra explícita com exceção catastrófica:**
   - `n >= 5`: recomendação plena (`is_small_sample=False`).
   - `3 <= n <= 4`: marcada com `is_small_sample=True` e `sample_badge="amostra pequena · n=X"`.
   - `n <= 2`: descartada por padrão, exceto no Nível 1 quando `max_cp_loss >= 300`, marcada como `is_catastrophic_single=True` e `sample_badge="erro grave único"`.
2. **Score com shrinkage e sinal correto no Nível 2:**
   - Usar `shrunk_score_pct` (`bayesian_shrunk_score`) na elegibilidade e no cálculo de `estimated_gain_pct = round(practical_win_pct - current_shrunk_score_pct, 1)`.
   - Descartar variantes cujo `estimated_gain_pct <= 0.0` quando `practical_win_pct` estiver disponível.
3. **Classificação canônica por sistema do jogador (`opening_systems.py`):**
   - Mapear cada partida para `(side, system_slug)` com base nos lances feitos **pelo usuário** e na resposta principal, absorvendo desvios do oponente no sistema pai.
4. **Deduplicação Crushing vs Nível 1:**
   - Excluir de `level1_move_adjustments` pares `(user_color, fen_key)` presentes em `crushing_lines` (tanto `trigger_fen_key` quanto `post_blunder_fen_key`).

## Consequências
- **Positivas:** menos ruído de amostras minúsculas, recomendações de Nível 2 com sinal matematicamente confiável, repertório consolidado no que o usuário realmente joga e separação limpa entre erros próprios e golpes contra erros do oponente.
- **Negativas / Trade-offs:** menos itens exibidos em períodos muito curtos ou amostras iniciais pequenas — o que é intencional para preservar confiança estatística.

## Alternativas Consideradas
- *Manter `n=1` para qualquer erro >= 120 cp:* rejeitado por gerar falsos positivos frequentes em partidas isoladas.
- *Descartar todo `n=1` sem exceção:* rejeitado porque erros catastróficos (`>= 300 cp`, como pendurar peça/dama) carregam valor imediato de aprendizado mesmo em ocorrência única.
