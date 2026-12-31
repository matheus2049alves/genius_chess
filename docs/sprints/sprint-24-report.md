# Sprint 24 · Verificar a réplica e acompanhar progresso

**Referência** `c221917`

## Entrega

- O Diagnóstico compara as 30 partidas anteriores com as 30 mais recentes de cada ritmo no recorte selecionado. A tabela usa o cálculo da Sprint 23 para quedas, oportunidades e partidas afetadas. Os ratings medianos do jogador e dos adversários vêm dos PGNs e têm variações próprias. Os exemplos abrem as partidas e decisões do bloco de origem. Uma variação exibida como zero fica sem seta.
- O ciclo começa quando o jogador confirma o tema, a pergunta, o ritmo, o controle e o horário do marco. A interface oferece Rapid 10+0 como valor inicial quando o diagnóstico está em Rapid. A referência guarda até 30 partidas analisadas antes do marco. O acompanhamento ordena as partidas concluídas por início verificado e ID, distingue as que ainda aguardam análise e aponta partidas com início indeterminado. O bloco fecha depois da análise das primeiras 30 elegíveis, com IDs, dados e versão da métrica gravados. O diagnóstico informa a amostra necessária e sugere o próximo treino quando há evidência.
- O Treino mostra retenção independente de 7 a 20 dias e a partir de 21 dias. Cada janela usa a primeira ação com resultado registrado da primeira reapresentação elegível de cada posição ou linha. Dica, revelação e erro contam como ausência de acerto independente. Posições que ainda aguardam o prazo ou a reapresentação aparecem à parte. O ciclo também distingue a incidência do tema do reencontro exato de uma posição estudada.
- Na revisão sem pistas, a primeira escolha abre a previsão opcional da réplica. O tabuleiro volta à posição após o lance original e solicita uma jogada do adversário. A comparação indica a resposta da partida e a fonte da sugestão do motor. Com cache incompleto, o motor interativo tem até 1,8 s. A previsão pode ser pulada e fica em um registro separado das tentativas e da nota SM-2. Tanto a etapa quanto o resultado podem ser retomados na mesma apresentação.

## Verificação

- Pytest com 105 testes aprovados, Ruff e build Vite aprovados. Playwright com 15 cenários no Edge em desenvolvimento e no build de produção. No build conectado à cópia, conferi a tabela a 1366 × 768 e 390 × 844, a troca de notação por teclado e a reversão da barra lateral no desktop. Permanecem os avisos conhecidos do Python 3.14 e da importação dinâmica de `chess.js`.
- A referência foi reconstruída na cópia com as 175 partidas Rapid mais antigas por data e ID. A API e uma consulta SQLite independente reproduziram 51/473 → 40/560 quedas de meio-jogo, 27/178 → 16/171 perto do equilíbrio e 14/42 → 6/42 após erro rival. A mediana dos adversários passou de 1523,5 para 1565,5. Na cópia íntegra, com 196 Rapid e 1.249 Blitz, o meio-jogo recente foi de 39/503 → 45/575.
- Na 4113, o tabuleiro passou a pedir uma decisão das pretas após 14.De2 e a comparação devolveu …Da5+. Na 24008, a resposta após 12.Bd5 foi …c6. As duas sugestões coincidiram com a linha em cache. Os testes cobriram também motor ausente ou lento, cache incompleto e lance ilegal.
- As migrações acrescentaram duas tabelas e um índice. Duas inicializações na cópia preservaram 1.445 partidas, 91.598 meios-lances, 3.214 cartões, cinco logs, cinco apresentações, quatro tentativas, quatro conclusões, 19 testes de capítulos e dez créditos. O SQLite reportou zero violações de chaves estrangeiras em ambas.
- Dez entradas em Rapid no build, Edge headless a 1366 × 768 e API local, do clique no Treino até a posição de resposta após o último lance adversário. Tempos em milissegundos `1262, 1168, 1168, 1208, 1172, 1170, 1184, 1194, 1202, 1157`. A mediana observada foi 1,18 s, ante 2,25 s no registro da Sprint 21. As duas medições usaram cópias de épocas diferentes.

## Marco de fechamento

O início do ciclo pessoal fica pendente até a confirmação no Diagnóstico. No ensaio de uso, refaça um exercício vencido sem dica, preveja a réplica em uma vitória e em uma derrota e abra os exemplos de uma taxa. Ao completar as 30 partidas do ciclo, confira a incidência do tema nos dois blocos e se o próximo treino sugerido corresponde ao que você viu nas partidas.
