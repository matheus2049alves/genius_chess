# ADR-0009: Sessão Diária Curada (`15/dia`), Filtro `ΔWin%` e Treinador de Linha Completa

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
Após a análise automática contínua de ~925+ partidas, o banco acumulou mais de 2.800–3.600 drills vencendo imediatamente no dia 1 — sendo ~24% posições já ganhas/perdidas sem queda relevante de probabilidade de vitória. Além disso:
1. Cartões de repertório `rep:<id>:<ply>` mostravam o tabuleiro inicial vazio no `ply 0` e quebravam a memorização da variante.
2. Os botões **Treinar esta posição** abriam o 1º item genérico da fila em vez da posição clicada.
3. Na tela de Treino, o cabeçalho alto empurrava o tabuleiro para fora da dobra, não havia animação do lance adversário e o usuário podia marcar **Fácil** mesmo após errar ou revelar a resposta.

## Decisão
1. **Qualificação por `ΔWin%` e poda segura (`srs_service.py`):**
   - Ignora ruído trivial quando `(win_before >= 92% e win_after >= 85%)` ou `win_before <= 8%`.
   - Limiares: `opening_line >= 12%` (`cp_loss >= 100`), `tactic >= 14%` (com `eval_before >= +200 cp`), `game_blunder >= 15%`, `endgame >= 14%`.
   - `prune_noisy_untouched_reviews` remove **apenas** itens com `streak = 0` que não passam no filtro `ΔWin%` ou cartões antigos `rep:<id>:<ply>` não iniciados, preservando todo progresso já estudado (`streak > 0`).
2. **Sessão Diária Curada (`GET /api/reviews/daily-session`, padrão `15/dia`):**
   - Prioriza: (1) revisões ativas vencidas (`streak > 0`), (2) linhas de repertório (`rep_line:<id>`), (3) erros inéditos (`streak = 0`) de maior impacto/recência respeitando o ritmo global (`rapid`/`blitz`) e balanceando categorias quando `kind` não é filtrado.
3. **Treino de Linha Completa (`rep_line:<repertoire_line_id>`):**
   - Cada linha salva no repertório vira 1 exercício interativo completo (`line_moves_uci`/`line_moves_san`): o usuário executa seus lances e o app responde automaticamente os lances do adversário até o fim da linha.
4. **Foco exato (`POST /api/reviews/focus`):**
   - Resolve ou cria o `review_item` correspondente a `{game_id, ply}` ou `{repertoire_line_id}`, fazendo todo botão **Treinar esta posição** abrir exatamente o lance clicado.
5. **Ergonomia e honestidade SM-2 (`DrillsScreen.tsx`):**
   - Layout compacto em viewport única (sem botão manual *"Gerar novos drills"* e sem lista de *spoilers* `snake_case`).
   - Animação do último lance do adversário via `prev_fen` → `fen_before` + `opponent_last_move_uci`.
   - Se errou ou revelou a resposta, bloqueia `Bom`/`Fácil` e oferece avanço direto (`quality = 1`, volta amanhã). Se acertou de primeira, oferece `Continuar · Bom [Espaço]` ao lado de `Difícil` e `Fácil` (`1`/`2`/`3`).

## Consequências
- **Positivas:** rotina diária sustentável (~10–15 min/dia), zero exercícios triviais de posições `+9,0`, memorização natural de linhas de abertura e atalhos de teclado fluidos.
- **Negativas / Trade-offs:** itens legados `rep:<id>:<ply>` que já tiverem `streak > 0` continuam sendo resolvidos em modo compatibilidade.

## Alternativas Consideradas
- **Despejar toda a fila de 2.800+ itens na UI:** descartado por gerar fadiga imediata e baixa retenção.
- **Resetar a tabela `review_items` inteira:** descartado para preservar histórico já estudado (`streak > 0`).