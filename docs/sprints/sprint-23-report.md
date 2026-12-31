# Sprint 23 · Do diagnóstico à decisão

**Referência** `88a2138`

**Status** Implementação e verificação técnica concluídas. Marcos de uso das sprints 22 e 23 pendentes.

## Entrega

- Diagnóstico, Partidas e a seleção dos exercícios usam o mesmo cálculo de queda grave, com corte de 15 pontos percentuais na perspectiva de quem moveu. O diagnóstico conta decisões avaliadas, quedas e partidas distintas. Partidas mantém o corte de 12 pp para navegar entre momentos críticos. O relatório técnico e a CLI identificam as perdas de 200 cp. A série histórica de snapshots mantém sua definição original.
- Cada ritmo mostra até 60 partidas em dois blocos, as taxas por situação e as partidas afetadas. O foco sugerido prioriza recorrência, partidas afetadas e taxa, com limites de amostra por tema. A resposta após erro do adversário pode coexistir com a situação de avaliação sem duplicar decisões no total. O relógio usa o saldo após o lance e expõe o denominador de decisões com avaliação e relógio. A lista abre os mesmos IDs e mantém cor e período ao voltar para Diagnóstico.
- A série abre no Treino com até cinco decisões de partidas distintas. Ela prioriza duas revisões devidas do ritmo e usa decisões recentes do tema para as demais posições, inclusive de vitórias. Quando faltam revisões devidas, pode completar com novas decisões do tema. Quando há pouco material, mostra uma série curta e explica a disponibilidade.
- O modo sem pistas mostra o tabuleiro anterior ao lance, o turno e a linha até a última jogada adversária. Após uma tentativa avaliada, a interface libera a comparação e a análise livre da partida. O retorno à série e a recarga na mesma aba conservam o exercício. A confirmação usa o agendamento idempotente da Sprint 22 e conta para a meta global.
- A cópia local tinha uma versão de `review_attempts` sem `active_ms`. O startup agora acrescenta a coluna quando necessário. A duração dos registros antigos permanece desconhecida e novas tentativas registram o valor recebido.

## Verificação

- Pytest com 91 testes aprovados, Ruff e build Vite aprovados. Playwright com 13 cenários no Edge em desenvolvimento e no build de produção. Permanecem os avisos conhecidos do Python 3.14 e da importação dinâmica de `chess.js`.
- A cópia da base tinha 196 Rapid e 1.249 Blitz. Para conferir a referência, selecionei as 175 Rapid mais antigas por data e ID, que reproduziram as contagens históricas. O cálculo do app e uma consulta SQLite independente concordaram em 279/3.214 quedas de meio-jogo, 124/1.133 em equilíbrio, 108 dessas terminando em ≤ −150 cp e 61/273 respostas após erro rival. O saldo abaixo de 30 s após o lance registrou 3 quedas em 25 decisões. Na 637, meio-lance 92, a perspectiva das pretas foi +609 → 0 cp, queda de 40,4 pp.
- Nas últimas 60 da referência reconstruída, o foco de equilíbrio reproduziu 43/349, com 36 chegando a ≤ −150 cp e 26 partidas afetadas. A rota de Partidas devolveu exatamente esses 26 IDs. Nas últimas 60 da cópia atual, foram 40/406, com 35 chegando a ≤ −150 cp e 28 partidas afetadas. No build, a lista do tema abriu as 28 partidas e a série teve cinco posições distintas. Nesse recorte havia uma revisão devida elegível e a série foi completada pelo próprio tema. O teste com dados sintéticos confirmou a distribuição de duas revisões e três decisões recentes.
- No Edge a 1366 × 768 e 390 × 844, verifiquei navegação, alternância da lateral e notação em português. O caso 4113 abriu antes de 14.De2. O DOM acessível omitiu a solução, a refutação e o resultado enquanto a posição aguardava a resposta. Jogar 14.Df4 liberou a comparação, a análise livre e o retorno ao mesmo exercício. A conclusão gravou a revisão. Os ensaios usaram cópias temporárias com zero violações de chaves estrangeiras. Depois da conclusão, dois startups mantiveram os mesmos totais de cartões, logs, apresentações, tentativas, conclusões, testes de capítulo e créditos.

## Marco 23 → 24

Resolva cinco posições sem abrir a análise livre. Registre se alguma pista antecipou a resposta e se entendeu por que cada posição apareceu. Depois de um Rapid, revise uma decisão da partida antes de ver o motor e anote a data de início do treino. Uma vitória recente serve para o ensaio de revisão se você não jogar nesse dia. O teste de uso entre dois dias da Sprint 22 também segue pendente.
