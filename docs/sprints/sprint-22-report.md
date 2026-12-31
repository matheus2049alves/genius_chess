# Sprint 22 · Memória do treino

**Referência** `9840a88`

**Status** Implementação e verificação técnica concluídas. Marco de uso entre dois dias pendente.

## Entrega

- O Treino grava a posição apresentada, as jogadas em ordem, dicas, revelações, alternativas validadas e duração ativa. A recarga recupera a posição e o ponto da linha no mesmo navegador. A interface distingue acerto independente, acerto com dica, correção, revelação e validação indisponível.
- A confirmação da revisão atualiza o SM-2 e a meta em uma transação. Reenvios devolvem a confirmação original. O feedback mostra a data de retorno depois de salvar. Uma correção imediata conserva a primeira resposta errada e a nota de falha.
- Uma revisão nova vence no começo do dia local previsto pelo SM-2. Uma falha vencida entra antes dos inéditos. A migração é aditiva e o startup protege cartões com histórico ou apresentações, inclusive os que têm sequência zero.
- O crédito em partida exige estudo anterior da decisão e início confiável no PGN. Um reencontro registra acerto, erro ou veredito indeterminado. Fonte, identificador externo e meio-lance limitam a um avanço; capítulos sem reencontro registrado ficam sem taxa. Os créditos anteriores continuam identificados à parte.
- A identidade dos eventos e a transação de conclusão estão descritas no [ADR 0021](../adr/0021-durable-drill-attempts.md).

## Verificação

- Linha de base de 78 testes reproduzida. A entrega passou em 81 testes de backend, Ruff e build Vite. O teste de relógio confirmou uma falha às 23h50, vencida na manhã seguinte em São Paulo e escolhida antes de 220 inéditos. A suíte confirmou uma conclusão em reenvios concorrentes e reversão do agendamento quando a gravação da conclusão falha.
- Dez cenários Playwright passaram no Edge headless em desenvolvimento e no build de produção. A correção com recarga e reenvio rodou a 1366 × 768 e o acerto com dica a 390 × 844. Os demais cenários cobriram revelação, falha HTTP, validação indisponível e os fluxos da Sprint 21. Permanecem os avisos conhecidos de Python 3.14 e da importação dinâmica de `chess.js`.
- A cópia de validação tinha 194 partidas rapid e 1.249 blitz. Em 637, o foco devolveu a FEN exata antes do meio-lance 92, com pretas a jogar. A resposta 46…Bc1 sobreviveu a um novo startup. A correção com 46…Db1+ e dois envios concorrentes preservaram as duas tentativas e gravaram uma conclusão com retorno em 01/01/2027.
- A cópia começou com 3.210 cartões, um log diário, 19 testes de capítulo e 10 créditos legados. O primeiro startup deixou 3.209 cartões e preservou os três históricos. O segundo manteve os totais e a primeira tentativa interrompida. O caso 637 acrescentou um log de conclusão. O reprocessamento da partida 24008 gerou zero avanços. A verificação encontrou zero referências órfãs a lances e zero violações de chaves estrangeiras. Os ensaios gravaram apenas na cópia SQLite.

## Marco 22 → 23

Em uma sessão à noite na cópia de validação, erre uma posição, corrija, resolva outra com dica e deixe uma terceira incompleta. Pela manhã, retome o exercício interrompido e confira a ordem da fila, a data de retorno e a classificação das respostas. O retorno de uso está pendente.
