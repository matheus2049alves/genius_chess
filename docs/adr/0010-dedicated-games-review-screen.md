# ADR-0010: Substituição da Gaveta Lateral pela Tela Dedicada `02 · Partidas`

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
Na Sprint 7 (`ADR-0008`), a análise de partidas foi entregue como uma gaveta lateral (`GameReviewDrawer`, largura máxima `760px`). No uso real, o espaço horizontal ficou apertado para exibir simultaneamente o tabuleiro, o gráfico `Win%`, o diagnóstico do lance com refutação e a lista de lances com tempos de relógio (`%clk`).

## Decisão
1. **Tela dedicada `02 · Partidas` (`GamesScreen.tsx`):**
   - Substitui `GameReviewDrawer` e aproveita a largura completa da folha principal (`1180px`).
   - Navegação principal passa a ter 4 abas diretas e claras: **`01 Diagnóstico`**, **`02 Partidas`**, **`03 Aberturas`**, **`04 Treino`**.
2. **Modo Lista amplo:**
   - Tabela completa (`Resultado`, `Adversário`, `Abertura`, `Precisão`, `Erros graves`, `Término`, `Data`), filtro por resultado (`Todas | Vitórias | Empates | Derrotas`), filtro opcional por ECO e paginação (`Carregar mais`).
3. **Modo Revisão espaçoso (2 colunas):**
   - Coluna esquerda (`520px`): tabuleiro `<ChessBoard />` tamanho cheio, controles `« ‹ › »`, botão **Próximo erro (`k/N`)**, atalhos `←`/`→` e gráfico `Win%` clicável (`520×96`).
   - Coluna direita: card de análise do lance com *badge* de julgamento, refutação destacada, relógio/tempo gasto, atalho **Treinar esta posição →** e lista rolável de lances em 2 colunas (`max-height: 410px`) com auto-scroll no lance ativo.
4. **Retorno contextual:**
   - Ao abrir uma partida ou filtro ECO a partir de `Diagnóstico`, `Aberturas` ou `Treino`, a tela exibe `← Voltar para <origem>` preservando o fluxo de estudo sem perder contexto.
5. **Backend inalterado:**
   - Os contratos `GET /api/games`, `GET /api/games/{game_id}`, análise `%clk` e `time_management` definidos no `ADR-0008` permanecem intactos.

## Consequências
- **Positivas:** leitura confortável, tabuleiro grande (`520px`), melhor visualização de relógio e refutações e navegação intuitiva entre telas.
- **Negativas / Trade-offs:** sai da visualização sobreposta (a tela de origem é trocada), compensado pelo botão explícito `← Voltar para <origem>`.

## Alternativas Consideradas
- **Modal amplo (`~1200px × 90vh`):** descartado pelo usuário em favor da aba dedicada `02 · Partidas`.
- **Manter gaveta lateral:** descartado por limitação de largura útil para análise de xadrez.