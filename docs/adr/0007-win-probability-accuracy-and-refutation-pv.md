# ADR-0007: Probabilidade de Vitória (`Win%`), Refutação PV e Higiene de UX

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
Com ~925 partidas reais analisadas em `data/lotus.db`, a auditoria de produto identificou limitações práticas do uso exclusivo de centipawns brutos e da disposição atual das telas:
1. Perdas de centipawns em posições já decididas (ex.: `+9,5 -> +6,8`) inflavam métricas de erro sem perda real de chance de vitória.
2. O worker descartava `info["pv"]` além de `pv[0]`, impedindo mostrar ao jogador **como** o adversário pune o erro (`refutation_san`).
3. Códigos ECO guarda-chuva (`A00`, `B00`, `B20`, `C00`, `C20`, `D00`) agrupavam aberturas distintas sob o nome e os lances do 1º jogo arbitrário.
4. A curva média de avaliação com sinal nos lances `1..40` sofria cancelamento algébrico (+5 com −5) e viés de sobrevivência.
5. Misturar `Rapid` (1597) e `Blitz` (1103) como padrão distorcia o diagnóstico; elementos de debug/protótipo (`localhost:8080`, rodapés `SQLite`/`SM-2`, limiares matemáticos) poluíam a leitura.

## Decisão
1. **Curva `Win%` e `Accuracy %` (modelo público Lichess):**
   - `win_pct(cp) = 50 + 50 * (2 / (1 + exp(-0.00368208 * clamp(cp, -1000, 1000))) - 1)`
   - `win_pct_loss = max(0, win_pct(before_user_cp) - win_pct(after_user_cp))`
   - `move_accuracy_pct(win_pct_loss) = clamp(103.1668 * exp(-0.04354 * win_pct_loss) - 3.1669, 0, 100)`
2. **Persistência de `pv_uci` e extração retroativa de refutação:**
   - Adicionar coluna `pv_uci TEXT` em `positions` via migração idempotente em `init_db`.
   - Salvar até 5 meios-lances da PV em novas análises (`StockfishEngine.analyze`).
   - Resolver `refutation_san` em lote consultando `positions` para `board_after` (funciona retroativamente em ~99,8% dos erros já salvos).
3. **Cobertura completa de aberturas no classificador:**
   - `_load_known_opening_fens` indexa todas as FENs intermediárias de `opening_catalog` e `repertoire_lines`.
4. **Agrupamento ECO fiel e faixas de lance:**
   - Para ECOs guarda-chuva (`A00`, `B00`, `B20`, `C00`, `C20`, `D00`), agrupar por `(eco, family_name, user_color)` e escolher `opening_name` e `sample_moves_san` mais frequentes (`Counter.most_common(1)`).
   - Substituir no dashboard a curva de `eval` com sinal por `move_buckets` (`1–10`, `11–20`, `21–30`, `31–40`, `41+`) com taxa de erros graves, `win_pct_loss` médio e precisão %.
5. **Linguagem de treinador e contexto global limpo:**
   - Remover rótulo `localhost:8080`, rodapés técnicos e limiares internos dos `reasons` do perfil.
   - Mover seletor global de ritmo (`Rapid` | `Blitz`, padrão `Rapid` na UI) e widget compacto de Sync/Stockfish para a sidebar.
   - Adicionar `level3_max_sample` e `level3_sample_ready` no recomendador para eliminar barra `57/10` enganosa quando o jogador já passou de 10 jogos.

## Consequências
- **Positivas:** diagnóstico retroativo imediato sem reanalisar partidas antigas, refutação visível nos erros, métricas imunes a viés de sobrevivência e interface limpa focada no jogador.
- **Negativas / Trade-offs:** partidas analisadas antes desta ADR têm `pv_uci = NULL` até eventual reanálise, mas já exibem o 1º lance de refutação via `positions.best_move_uci`.

## Alternativas Consideradas
- **Forçar reanálise completa de ~925 partidas:** descartado por custo desnecessário de CPU quando `board_after` já está em cache.
- **Manter `eval_curve` com média algébrica:** descartado por gerar interpretações enganosas de queda artificial.