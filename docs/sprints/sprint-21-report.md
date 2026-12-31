# Sprint 21 · Confiança no clique

**Referência** `75354cf`

**Status** Concluída. Marco de uso confirmado em 31/12/2026.

## Entrega

- O Treino mantém a categoria escolhida ou abre o lance ou capítulo solicitado primeiro. Uma falha de foco permite repetir o mesmo pedido. Trocar o ritmo invalida a carga anterior. O alvo explícito continua disponível após atingir a meta diária.
- A fila aplica o ritmo a revisões, novidades e ocorrências de FEN compartilhada antes de escolher o lote. A seleção usa ocorrências que passam pelo critério de perda da abertura, prioriza revisões vencidas e apresenta partidas distintas antes de reaproveitar uma origem. Exercícios de repertório aparecem com a indicação de que não têm ritmo. A meta de 15 continua global e os contadores de estoque indicam o filtro.
- O crédito de capítulo exige um lance próprio, a partir de `critical_ply_offset`, que distinga o capítulo. Um acerto no prefixo compartilhado não adianta a revisão. A anterioridade do estudo e a deduplicação por decisão entre capítulos ficam na Sprint 22.
- O Diagnóstico mostra as métricas assim que chegam, com acesso ao Treino durante a carga. Busca sugestões suplementares quando faltam erros de abertura agrupados. Aberturas recarrega detalhe e seção ao mudar o ritmo e recupera o capítulo selecionado se ele continuar disponível.

## Verificação

- Linha de base reproduzida em `75354cf`. O backend passou em 76 testes. No Edge, Tática voltava para Todos, um clique de foco provocava três cargas diárias e a falha de foco não oferecia nova tentativa.
- A bateria da entrega passou com 78 testes de backend, Ruff e build Vite. A suíte Python usou `uvloop` neste ambiente para permitir a comunicação do SQLite assíncrono com o loop de eventos. As integrações usaram dados temporários, Explorer simulado quando necessário e URL padrão de teste em loopback. Permanecem os avisos já conhecidos de Python 3.14 e da importação dinâmica de `chess.js`.
- Os seis cenários Playwright passaram no Edge headless em desenvolvimento e no build. Cobrem as entradas pelo Diagnóstico, por Partidas e por Aberturas, a meta concluída, o erro de foco, a resposta antiga de Rapid e a falha nas sugestões.
- A cópia SQLite tinha 175 partidas de rapid e 1.247 de blitz. O foco na 24008 antes de 10.Cf1 (meio-lance 19, brancas) e na 637 antes de 46…Bc1 (meio-lance 92, pretas) devolveu a FEN exata da origem. O percurso Partidas → Treino foi confirmado no Edge a 1366 × 768 para a 24008 e a 390 × 844 para a 637. As filas verificadas por ritmo só continham partidas do ritmo pedido. O reprocessamento da 24008 preservou os sete créditos históricos e gerou zero créditos novos.
- Dez entradas em Rapid no build, Edge headless a 1366 × 768 e API local, medidas do clique no Treino até o tabuleiro exibir a posição de resposta após o último lance adversário. Tempos em milissegundos `2471, 2302, 2201, 2157, 2210, 2286, 2102, 2556, 2205, 2482`. Mediana de 2,25 s para comparar com a Sprint 24.
- A entrega não exige migração de esquema. A base de uso ficou fora dos ensaios de foco, de análise e de crédito.

## Marco 21 → 22

O usuário confirmou a validação de uso em 31/12/2026. A Sprint 22 pode começar pelo ADR 0021, que define como registrar apresentações, tentativas e conclusões sem duplicar o agendamento.
