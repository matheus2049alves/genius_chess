# Genius Chess · plano de implementação das sprints 21 a 24

Proposta para quatro semanas a partir do início da implementação. Base de referência `75354cf`, após a sprint 20. Os números **#1 a #17** remetem à [tabela da análise](../analise-melhorias.md#ordem-de-ataque). Os números **01 a 04** identificam as telas. O plano não altera as decisões de Aberturas dos ADRs 0014 a 0020.

## O que deve mudar em um mês

Ao abrir o Genius Chess, você encontra um motivo verificável para treinar, resolve posições das suas partidas de rapid sem ver a solução e volta no dia seguinte aos erros certos. Ao jogar de novo, consegue distinguir o que memorizou do que passou a fazer melhor na partida.

Assumo **2000 em rapid** como prioridade, uma pessoa implementando, quatro semanas de cinco dias úteis e uso normal do app entre entregas. Cada semana tem quatro dias de trabalho previsto, incluindo os testes associados, e um dia para validação, correções e registro. São estimativas para recortes específicos do relatório. Se uma entrega estourar, aplicar os cortes indicados antes de ocupar a semana seguinte.

| Semana | Sprint | Entrega que você experimenta | Itens da análise | Orçamento de implementação |
|---|---|---|---|---|
| 1 | 21 | Treinar exatamente o que escolheu, no ritmo selecionado | #1, parte de #4 e #6 | 2,5 dias de navegação e fila, 0,75 de crédito, 0,75 de carregamento |
| 2 | 22 | Errar, corrigir, sair e reencontrar a revisão no dia seguinte | #4, #12, precaução de #17 | 1,5 dia de persistência, 1,5 de agendamento e crédito, 1 de feedback |
| 3 | 23 | Abrir um foco de meio-jogo com denominador e resolver sem pistas | #2, primeira parte de #3, parte de #8 | 2,5 dias de diagnóstico e seleção, 1,5 de revisão sem pistas |
| 4 | 24 | Prever uma réplica e acompanhar os próximos 30 rapid | #5, segunda parte de #3, verificação mínima de #7 | 2,5 dias de comparação e ciclo, 1,5 de réplica guiada |

**Compromisso do mês.** Fechar #1 e #12, entregar o núcleo de #2, #3, #4 e #5 e corrigir os bloqueios imediatos de #6 e #8. A réplica de #3 começa na linha da partida, com verificação limitada de #7. É o primeiro corte se faltar tempo. O escopo completo das ideias mais caras está na [sequência posterior](#sprints-posteriores-condicionais).

### Como executar as sessões

- **Modelo de implementação** recomendado para lógica delimitada e integração é `gpt-6.2-sol` com raciocínio `medium`. Para aplicar contratos já decididos em tipos, textos, estilos, casos de teste repetitivos e documentação, usar `gpt-6-luna` com `low`. Manter o modelo da semana se a troca custar mais contexto do que economiza.
- **Decisões arquiteturais** usam `gpt-6.3-astra` com `high` somente nos pontos explicitamente indicados. Encerrar essa etapa com um ADR curto, os invariantes e exemplos de falha. Voltar ao modelo de implementação para o restante. Os identificadores são os disponíveis no ambiente consultado.
- **Sessão nova** começa lendo `AGENTS.md`, este plano, as seções pertinentes da análise e o relatório de entrega anterior. **Continuar** significa reusar o contexto da sprint indicada após seu teste. Se houve mudanças externas ou o contexto já não contém os contratos, iniciar nova sessão com os mesmos documentos.
- Ao fim de cada semana, registrar em `docs/sprints/sprint-NN-report.md` as mudanças, testes e resultados, evidência no build, dados de migração, pendências e seu retorno. Parar antes da próxima sprint para o teste de uso descrito em cada marco. Corrigir na mesma sessão os defeitos que impedirem o aceite. Registrar sugestões novas sem ampliar automaticamente o mês.

## Sprint 21 · semana 1 · confiança no clique

**Objetivo.** Fazer cada entrada no Treino respeitar a posição, a categoria e o ritmo escolhidos, mesmo com respostas lentas.

**Modelo e sessão.** Sessão nova após o planejamento. `gpt-6.2-sol` · `medium` para concorrência e seleção, `gpt-6-luna` · `low` para mensagens, tipos e casos repetitivos. Usar os contratos existentes dos ADRs 0009 e 0013.

### Itens e ordem de implementação

1. **#1 — reproduzir antes de corrigir.** Criar um teste de navegador no frontend, preferencialmente Playwright com Chromium e verificação manual no Edge. Preparar respostas de API controladas, uma atrasada, e um percurso real num banco temporário. Cobrir o salto de categoria e o foco explícito como caminhos separados.
2. **#1 — uma única carga válida.** Em `App.tsx` e `DrillsScreen.tsx`, guardar origem, ritmo, categoria e alvo até a interface confirmar o primeiro item. Dar prioridade a lance ou capítulo explícito, depois filtro, depois fila geral. Cancelar ou ignorar respostas antigas. Consumir o salto sem recarregar Todos. Uma falha de foco mantém o alvo e permite tentar novamente. Um treino explícito continua disponível com a meta concluída.
3. **#1 — selecionar no servidor.** Em `srs_service.get_daily_workout_session` e `_resolve_review_item`, filtrar a origem antes do limite para revisões, novidades e posições agrupadas. Em `pos:`, selecionar uma ocorrência qualificada do ritmo pedido e confirmar a perda relevante. Ordenar por vencimento e data da partida, diversificar a primeira série e preencher vagas de referências inválidas. Cursos sem ritmo ficam identificados à parte. Reservar a soma dos ritmos para Ambos. Manter a meta diária global de 15 e identificar o alcance dos contadores.
4. **#4 — conter créditos falsos imediatamente.** Em `credit_reviews_from_game`, excluir prefixos comuns antes da decisão discriminante do capítulo, respeitar `critical_ply_offset` e a vez do jogador. Se não for possível provar o encontro, não avançar o capítulo. Preservar os créditos antigos. A verificação temporal e de duplicidade entre itens fecha na semana 2.
5. **#6 — liberar a entrada.** Em `DashboardScreen.loadData`, renderizar métricas sem aguardar o recomendador e só pedir as sugestões suplementares quando necessárias. Manter Treino acessível durante a carga. Vincular dados e rótulo ao mesmo filtro, descartar respostas antigas e distinguir erro de filtro vazio. Em `OpeningsScreen`, invalidar detalhe e seção ao trocar o ritmo, preservando a seleção válida.

### Aceite verificável

- [ ] Em 02, Treinar na 24008 em 10.Cf1 abre a posição **antes** do meio-lance 19, brancas a jogar, com a mesma FEN da origem. Repetir com a 637 no meio-lance 92, pretas a jogar. Nem resposta tardia, nem meta completa trocam o alvo.
- [ ] Em 01, o salto para Tática permanece em Tática. Falha simulada de `/reviews/focus` mostra nova tentativa. Há zero exercícios com partida de blitz em Rapid e vice-versa, inclusive entre vencidos e `pos:`. Com três elegíveis, mostrar três e explicar o fim da fila.
- [ ] Reproduzir 1.e4 da Philidor não credita nenhum dos seis capítulos do incidente. Uma posição crítica própria válida continua elegível.
- [ ] Alternar Rapid → Blitz → Rapid com atraso artificial não mistura amostras nem mantém faixa antiga em 03. Falhar recomendações preserva diagnóstico e acesso ao treino. Medir dez acessos até o tabuleiro interativo e guardar os tempos como referência de #6.

**Testes.** Ampliar `test_daily_workout_and_line_drills.py` e `test_contextual_drills_and_ingame_credit.py` com FEN compartilhada, mesma partida repetida, item sem ritmo, resposta não qualificada e prefixo comum. Criar `frontend/e2e/foco.spec.ts` para 01/02/03 → 04, respostas invertidas, retorno de erro e troca de ritmo. Executar em desenvolvimento e no build de produção. Rodar a bateria comum.

**Marco 21 → 22 com você · 10 minutos.** Escolha uma vitória recente e uma derrota, abra um erro de cada e confira cor, tabuleiro e último lance adversário. Em Rapid, resolva três itens e abra a origem de um deles. Mude para Blitz e confira a troca. Informe qualquer divergência com partida e lance. Se o foco escapar uma vez, corrigir antes de iniciar a 22.

**Fora.** Redefinir Tática, persistir tentativas, reconstruir créditos antigos, pré-calcular o histórico e restaurar toda a navegação de 02/03. Se faltar tempo, adiar o carregamento sob demanda das sugestões, mantendo o isolamento dos filtros.

## Sprint 22 · semana 2 · memória do treino

**Objetivo.** Registrar o que aconteceu na primeira tentativa e garantir que um erro volte no próximo dia de estudo.

**Modelo e sessão.** Sessão nova. `gpt-6.3-astra` · `high` apenas para decidir identidade, transações, migração e idempotência no ADR 0021 proposto. Depois `gpt-6.2-sol` · `medium` para SRS e `gpt-6-luna` · `low` para feedback e tipos definidos.

### Itens e ordem de implementação

1. **#4 e precaução de #17 — persistência aditiva.** Distinguir apresentação, tentativa e conclusão. Registrar uma chave estável da sessão e do exercício, origem, perfil local, ritmo, partida e meio-lance ou seção e versão, lado, FEN, jogada, ordem, ajuda, revelação, alternativa, duração ativa e horário. Chave única por apresentação e ordem. Preservar os campos antigos de `review_logs` e o histórico de testes. Primeira tentativa antiga desconhecida continua desconhecida.
2. **#4 — separar observar de agendar.** Atualizar `routers/reviews.py`, schemas, cliente e `DrillsScreen`. Persistir inclusive o acerto validado localmente, a dica antes de jogar e a revelação. Uma recarga restaura o exercício interrompido. Confirmar conclusão, log e agendamento numa transação idempotente. Repetir a mesma requisição devolve o resultado já salvo. Não disparar SM-2 a cada tentativa.
3. **#4 — recuperar erros.** Usar histórico e dia local para distinguir falha vencida de novidade, mesmo com `streak=0`. Colocar falhas devidas antes das inéditas e proteger registros na poda e deduplicação do startup. Eventos ficam em UTC, vencimento pedagógico e meta seguem o dia local. Conservar intervalos de itens legados. Não contar correção imediata como retenção.
4. **#4 — crédito por jogo real.** Exigir estudo anterior comprovado, partida iniciada depois dele e resposta crítica correta ou equivalente verificada. Usar o início do PGN quando disponível, pois `played_at` pode representar o término. Sem ordem temporal confiável, registrar como indeterminado. Uma decisão gera no máximo um avanço por partida e meio-lance, mesmo após reimportar ou entre capítulos. Registrar também o reencontro errado. Distinguir ausência de oportunidade de erro.
5. **#12 — feedback e confirmação.** Diferenciar primeira tentativa independente, com dica, corrigida, revelada e validação indisponível. Mostrar o estado pendente até receber a confirmação de gravação, a data real de retorno depois e nova tentativa em caso de falha. Manter o bloqueio de Fácil após erro. Reaproveitar o tratamento de dica de `OpeningTestPanel`.

### Aceite verificável

- [ ] Na 637, jogar 46…Bc1 e depois 46…Db1+ preserva as duas tentativas, primeira incorreta, conclusão corrigida, uma atualização SM-2 e um único incremento da meta. Dica seguida de acerto não conta como acerto independente.
- [ ] Fechar após erro, reabrir, corrigir e enviar Continuar duas vezes não perde a primeira resposta nem duplica a conclusão. Erro de comunicação não registra erro de xadrez. Mostrar resposta sem confirmar não anuncia agendamento salvo.
- [ ] Erro às 23h50 de São Paulo está entre as primeiras revisões devidas às 08h do dia seguinte, à frente de centenas de novidades. Reiniciar duas vezes mantém tentativas, itens estudados e histórico antigo.
- [ ] Uma partida anterior importada tarde e um prefixo comum dão zero avanços. Um reencontro válido processado duas vezes dá um avanço. O erro posterior fica observável e um capítulo nunca reencontrado fica sem taxa.

**Testes.** Estender `test_srs_service.py`, `test_contextual_drills_and_ingame_credit.py`, `test_db_and_health.py` e `test_daily_workout_and_line_drills.py`. Criar casos de relógio controlado, migração dupla, exclusão em cascata, reenvio concorrente, erro de transação e primeiro lance de uma linha com várias decisões. Criar `frontend/e2e/tentativas.spec.ts` para dica, revelação, erro → acerto, falha HTTP e recarga. Conferir dados antes e depois numa cópia. Rodar a bateria comum.

**Marco 22 → 23 com você · duas sessões curtas.** À noite, erre uma posição de propósito, corrija, resolva outra com dica e deixe uma terceira incompleta. Pela manhã, confira retomada, ordem, data e classificação das respostas. Faça o ensaio intencional na cópia de validação para não contaminar suas métricas. Se o histórico divergir da experiência, corrigir antes de usar esses eventos em 23 e 24.

**Fora.** Reconstrução retroativa de tentativas, troca do SM-2, redesenho de domínio de Aberturas e contas. Em caso de atraso, adiar a duração ativa e o detalhamento visual de reencontros, preservando os eventos, a primeira tentativa e a integridade da fila.

## Sprint 23 · semana 3 · do diagnóstico à decisão

**Objetivo.** Transformar as quedas de meio-jogo em uma série curta que você resolve antes de receber qualquer pista do motor.

**Modelo e sessão.** Sessão nova para concentrar a análise em métricas e seleção. `gpt-6.2-sol` · `medium` para regras, consultas e estado da revisão, `gpt-6-luna` · `low` para componentes de apresentação e testes tabelados. Reutilizar o contrato da 22.

### Itens e ordem de implementação

1. **#2 — uma definição compartilhada.** Extrair de `weakness_report.py` um cálculo reutilizável em analytics, partidas e treino. Considerar partidas concluídas, lances próprios, avaliações disponíveis na perspectiva correta e queda ≥15 pontos percentuais (pp) por `compute_win_pct_loss`. Contar decisões elegíveis, quedas e partidas distintas. Preservar a regra de 12 pp para explorar momentos críticos e os 200 centipeões como dado técnico identificado. Manter compatibilidade com a API e a CLI existentes.
2. **#2 — separar situações.** No meio-jogo, medir equilíbrio (−150 a +150 cp, inclusive), vantagem clara (≥+200 cp), defesa (abaixo de −150 cp) e faixa intermediária. Marcar resposta após erro adversário ≥15 pp como atributo adicional, sem duplicar lances no total. Separar vantagem reduzida mas ainda ≥+150, vantagem perdida e virada para ≤−150. Mostrar relógio com denominador e retirar inferências automáticas de pressão e de desempenho acima dos pares.
3. **#2 e #8 — explicar o foco.** Em 01, usar até 60 partidas recentes do ritmo dentro do recorte, em dois blocos de até 30. Exibir recorte, taxa e número de partidas afetadas em cada tema. Priorizar recorrência nos dois blocos, partidas distintas com queda grave e depois taxa por oportunidade, nessa ordem. Com menos de 10 partidas expostas ou 30 decisões por tema no recorte, mostrar exemplos sem veredito. Mostrar os dois ritmos separadamente em Ambos. Expor as partidas do tema em 02 pelos mesmos IDs, sem reclassificar por ECO. Levar o usuário de volta ao recorte.
4. **#2 e #3 — série de até cinco.** Em 01, Treinar abre 04 em um clique. Priorizar duas revisões devidas do ritmo e até três decisões recentes do tema, distintas por partida, incluindo vitórias. Deixar as revisões de outros temas identificáveis depois da resposta. Selecionar por decisão, abrangendo `tactic` e `game_blunder`, sem renomear cartões antigos. Se faltar material, completar com o mesmo tema ou encerrar antes de cinco. O turno obrigatório continua explícito e a série conta para a meta global.
5. **#3 — resolver antes de ver.** Reutilizar 04 para o modo sem pistas a partir de 01 ou de uma ação na lista de 02. Abrir a posição anterior à decisão. Ocultar resultado, categoria, último lance próprio errado, continuação, avaliação, gráfico, setas de solução e selos, inclusive nos textos acessíveis. Mostrar a linha anterior e a última jogada adversária. Depois da resposta, permitir análise livre na partida e retorno ao item. Preservar o caminho atual de revisão aberta.

### Aceite verificável

- [ ] Na referência congelada da análise, com todo o histórico rapid, obter 279/3.214 quedas de meio-jogo, 124/1.133 perto do equilíbrio, 108 dessas terminando em ≤−150 cp e 61/273 respostas após erro rival. As três quedas em apuro vêm do saldo após a jogada. Conferir também um exemplo de pretas.
- [ ] Nas últimas 60 rapid da mesma referência, o foco de equilíbrio mostra 43/349, 36 chegando a ≤−150 cp e 26 partidas afetadas. O link abre exatamente essas 26, com acesso ao lance. Os 124 erros do histórico são elegíveis pelo tema mesmo quando não classificados como Tática.
- [ ] Com estoque suficiente, um clique abre cinco posições de partidas distintas no ritmo escolhido, com o equilíbrio de revisões e novidades previsto. A série menor explica o motivo. As contagens do diagnóstico continuam incluindo ocorrências sem cartão treinável, com a diferença explícita.
- [ ] Ao abrir a 4113 antes de 14.De2, nenhuma pista visível ou lida por tecnologia assistiva revela …Da5+ ou o resultado. Após responder, há comparação e acesso ao lance. Um filtro sem partidas oferece limpar o recorte. Um tema raro não recebe recomendação categórica.

**Testes.** Ampliar `test_weakness_report.py`, `test_win_pct_and_refutation.py`, `test_game_drawer_and_clocks.py` e a suíte de sessão diária. Tabelar fronteiras ±150, +200, 14,99/15 pp, troca de cor, avaliação ausente, tema sobreposto, falta de amostra, decisão única e partidas repetidas. Criar `frontend/e2e/diagnostico-treino.spec.ts` para recorte → partida → retorno, série curta e ausência de pistas no DOM acessível. Rodar a bateria comum.

**Marco 23 → 24 com você · uma sessão e uma partida.** Faça cinco posições sem abrir a análise livre. Marque se alguma pista entregou a resposta e se entendeu por que cada caso apareceu. Jogue um rapid normal e, depois de terminar, tente resolver uma decisão da partida antes de ver o motor. Escolha uma pergunta que consiga lembrar na partida seguinte, por exemplo “Qual é a resposta mais forte depois da minha captura?”. Registrar a data de início desse treino para a semana 4. Se não jogar, testar a revisão com uma vitória recente.

**Fora.** Gerador de posições gêmeas, posição de controle automática, categorias adaptativas, recálculo de finais, correção geral de ECO, pré-cálculo completo e novo repertório. Se faltar tempo, limitar a seleção automática ao equilíbrio, mantendo as contagens dos demais temas e a revisão sem pistas.

## Sprint 24 · semana 4 · verificar a réplica e acompanhar progresso

**Objetivo.** Permitir que você confronte sua previsão com uma resposta concreta e acompanhe se o tema treinado reaparece nas partidas seguintes.

**Modelo e sessão.** Continuar a sessão da 23 após o marco, pois usa os mesmos recortes, exemplos e regras de avaliação. `gpt-6.2-sol` · `medium` para blocos, retenção e verificação de linha, `gpt-6-luna` · `low` para apresentação e testes de limites. Se surgir necessidade de redesenhar o cache do motor, reservar a decisão para a sprint 25.

### Itens e ordem de implementação

1. **#5 — dois blocos históricos.** Reutilizar o cálculo da 23. Selecionar até 60 partidas por ritmo, ordenadas por `played_at` e ID como desempate. Comparar as últimas 30 com as 30 anteriores, sem interseção. Mostrar em 01 quedas/oportunidades, partidas afetadas, rating próprio no PGN e mediana dos adversários. Separar variação em pp de variação de rating. Suprimir seta se a variação exibida for zero. Não derivar a série dos cinco snapshots legados.
2. **#5 — ciclo prospectivo.** Fixar tema, pergunta, ritmo, controle, versão da métrica e início confirmado no marco 23. Guardar a referência de até 30 partidas anteriores. Contar as primeiras 30 partidas elegíveis iniciadas após o marco, excluindo importações antigas, duplicatas e partidas em andamento. Exibir progresso parcial e IDs de origem. Tratar ausência de data de início verificável separadamente. Manter cada ciclo reproduzível, com corte e lista fechada de partidas ao concluir.
3. **#5 — separar retenção de transferência.** Em 04, usar a primeira resposta independente em reapresentações distintas, com janelas propostas de 7–20 dias e 21 dias ou mais desde o estudo inicial. Contar a primeira reapresentação elegível de cada posição por janela, incluindo falha, dica e revelação como ausência de acerto independente. Exibir quantas ainda não foram reavaliadas. Não antecipar vencimentos para preencher a estatística. Em 01, comparar incidência do tema por oportunidade nas novas partidas e separar reencontro exato da posição. Sem oportunidade ou prazo cumprido, exibir estado insuficiente.
4. **#3 e #7 — réplica guiada de um lance.** Após a primeira escolha do aluno e antes de mostrar a explicação, oferecer “O que o rival poderia ter jogado?”. Repor o lance original da partida, indicar claramente essa mudança e pedir uma jogada legal do rival. Usar a FEN após o lance original. Comparar com a resposta efetivamente jogada e a indicação do motor. Se faltar continuação, consultar o motor interativo só para a posição escolhida, com tempo limitado. Sem confirmação, identificar a fonte e mostrar apenas a comparação disponível. Registrar a previsão separadamente, sem nota nem penalidade SM-2. Avaliar a variante inventada pelo aluno exige a 25.
5. **#5 — conclusão prática.** Mostrar a decisão para o próximo bloco. Se só melhora o item conhecido, recomendar exemplos inéditos. Se o erro persiste em jogo e no treino, reabrir dois casos guiados. Se a taxa cair em dois blocos comparáveis, sugerir reduzir a frequência. Com dados insuficientes, manter a meta e informar o que falta medir.

### Aceite verificável

- [ ] No recorte de referência, 30 anteriores → 30 recentes reproduzem 51/473 → 40/560 no meio-jogo, 27/178 → 16/171 perto do equilíbrio e 14/42 → 6/42 após erro rival. Nenhum ID aparece nos dois blocos. Com 29, 30 ou 59 jogos, não afirmar melhora entre dois blocos completos.
- [ ] Ao iniciar um ciclo e importar uma partida antiga, o progresso permanece igual. Uma nova rapid 10+0 entra uma vez. Blitz não entra. Há indicação de ciclo em curso e nenhuma promessa de ganho de rating.
- [ ] Uma correção imediata não conta como retenção. Na simulação de três posições revistas na janela, uma independente, uma com dica e uma errada, mostrar 1/3. Uma quarta ainda não reapresentada aparece separada. O histórico anterior à 22 não infla o resultado.
- [ ] Na 4113, após 14.De2, o tabuleiro pede uma resposta das pretas e só depois mostra …Da5+. Na 24008, após 12.Bd5, conferir …c6. Uma previsão diferente não é declarada incorreta apenas por divergir da primeira linha. Motor ausente ou lento não impede concluir nem altera notas.

**Testes.** Criar `backend/tests/test_progress_blocks.py` com blocos incompletos, datas iguais, importação atrasada, duas cores, duas versões, zero oportunidades e janelas de retenção. Ampliar `test_interactive_review.py` com FEN após o lance, motor simulado, cache incompleto, resposta ilegal e timeout. Criar `frontend/e2e/progresso.spec.ts` para ciclo, ausência de dados, previsão e continuidade do treino. Executar bateria comum, repetir as dez medições da 21 e comparar os resultados.

**Marco de fechamento com você · 15 minutos.** Refaça um exercício vencido sem dica, preveja a réplica em uma vitória e em uma derrota e abra os exemplos de uma taxa do bloco. Confira se consegue escolher o próximo treino sem interpretar números soltos. Decida se continua o mesmo tema ou se o próximo investimento deve ser cálculo livre, navegação ou rapidez de abertura. Quando completar 30 rapid, revisar o sinal de jogo. O mês pode terminar com o bloco em andamento.

**Fora.** Julgamento de variantes livres, decisão de domínio por um único bloco, percentis populacionais e alteração automática de dificuldade. Se a capacidade apertar, mover a réplica guiada inteira para a 25. Não simular validação com a linha errada nem sacrificar o ciclo de 30 partidas.

## Verificação técnica comum às quatro entregas

1. Antes de iniciar, conferir a revisão do projeto e repetir a linha de base. A análise anterior registrou 76 testes passando com serviços simulados, Ruff e build aprovados. Esses resultados são históricos. Não houve execução de testes nesta etapa de planejamento.
2. Para testes automatizados, usar bases temporárias, PGNs sintéticos, relógio controlado e `FakeEngine`. Manter o Explorer habilitado apenas no cliente simulado que precisa dele, URL local e credenciais fictícias. Desligá-lo indiscriminadamente quebrou oito testes na análise. Não incorporar PGNs pessoais ao Git.
3. Para conferir os números do relatório, usar uma cópia SQLite consistente e isolada da referência de 30/12/2026, com 175 rapid e 1.247 blitz, se disponível. Criar a cópia antes de subir a API, pois o startup executa migrações e manutenção. Se a base mudou, documentar a diferença, fixar os IDs do recorte disponível e comparar contra consulta independente. Nunca fixar IDs pessoais no código ou exigir números antigos da base viva.
4. Executar os comandos abaixo da raiz. O último script deverá ser criado na 21. Usar backend destinado aos testes, com dados descartáveis, e compilar o frontend apontando para essa mesma API.

```bash
backend/.venv/bin/pytest -q backend/tests
backend/.venv/bin/ruff check backend
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

5. Confirmar manualmente no Edge em 1366×768 e 390×844, incluindo teclado, modo de notação, alternância da lateral e retomada. Verificar o fluxo crítico no build compilado. Em mudanças de banco, comparar itens, referências órfãs, logs, testes e créditos antes e depois de duas inicializações. Manter migrações aditivas. Para recuar, desativar o fluxo novo e preservar dados e colunas já gravados.
6. Considerar pronta a semana com testes anteriores e novos aprovados, sem regressão nos fluxos já aceitos, evidência do caso real e validação de uso registrada. A alta do rating e o volume de partidas jogadas não são condições de aceite de software.

## Dependências e riscos

| Dependência ou risco | Como detectar | Resposta prevista |
|---|---|---|
| #1 antecede #2 e #3 | O alvo muda após a segunda resposta HTTP | Bloquear a entrega até passar em produção com respostas invertidas |
| #4 antecede #5 | Tentativa sem origem, log duplicado ou vencido tratado como novo | Preservar histórico antigo, testar transação e reinício, excluir dados ambíguos das taxas novas |
| #2 define a população de #3, #5, #15 e #16 | Card, lista e série usam denominadores diferentes | Compartilhar seletor e versão da regra. Contar decisões e partidas separadamente |
| #7 condiciona o cálculo livre e #11 | Só seis das 279 posições críticas tinham variante principal. A reanálise do worker recria IDs usados por 2.520 cartões | Consultar posições selecionadas fora da reanálise global. Antes de permitir reprocessamento, preservar referências por partida e meio-lance e testar zero órfãs |
| #6 e #14 afetam a atualidade do foco | Um filtro antigo vence a corrida ou uma partida analisada não gerou treino | Vincular cada resposta ao recorte e identificar a última atualização. Até a recuperação automática, oferecer atualização manual sem perder a sessão |
| Amostras pequenas e treino repetido | O aluno lembra o cartão, mas ainda faltam partidas ou reencontros | Exibir denominadores e incerteza. Validar o software com dados simulados e aguardar as partidas reais para mudar a prescrição |
| Capacidade de quatro semanas | Um marco falha ou o dia de reserva se esgota | Corrigir perda de dados, seleção ou pontuação primeiro. Adiar extensões explicitadas em cada sprint e registrar o saldo. Não executar duas sprints simultaneamente sobre a mesma fila |

## Sprints posteriores condicionais

Estas semanas são opções de implementação para o restante do relatório, sem datas comprometidas. A numeração sugere a ordem em caso de execução integral. Reordenar conforme o marco 24. Cada linha representa **uma semana** com a mesma reserva de validação e a bateria comum. Os códigos de modelo da tabela significam **Sol** (`gpt-6.2-sol`), **Luna** (`gpt-6-luna`) e **Astra** (`gpt-6.3-astra`). Quando Astra aparece, o uso termina com a decisão arquitetural indicada.

| Sprint, objetivo e itens | Critério de aceite verificável | Testes a criar ou ampliar | Modelo, raciocínio e sessão | Marco com você e limite explícito |
|---|---|---|---|---|
| **25 · #3, #7.** Confirmar candidatas e réplicas na posição realmente jogada pelo aluno. | Verificar antes/depois com MultiPV seletivo, profundidade atingida e versão separadas do histórico. Na 2692, divergência de melhor lance pede confirmação. Sem estabilidade, suspender nota. Zero cartões órfãos após reanalisar uma partida de teste | `test_analysis_worker`, `test_interactive_review`, teste de variante alternativa, repetição, cache legado e timeout | Nova. Astra `high` só para identidade de posição, histórico e cache. Sol `medium` para execução | Testar duas alternativas próprias e jogar a refutação. Fora análise em massa e partidas completas |
| **26 · #8, #12.** Preservar a amostra e o ponto de retorno nas quatro telas. | B50 de 01 abre os mesmos 42 jogos da referência. Empates em rapid mostra seis antes da paginação. Voltar restaura variante, posição da lista ou capítulo. O teste histórico 3/3 não vira 3/9 | `test_opening_classifier_and_stats`, `test_game_drawer_and_clocks`, `test_opening_courses_and_trails`, navegador com paginação e volta | Nova. Sol `medium`, Luna `low` para rótulos e datas | Abrir uma família, filtrar, treinar e retornar. Fora unificar conceitos de família, sistema e ECO |
| **27 · #6.** Reduzir o tempo até o tabuleiro separando sessão, relatório e recomendação. | Em nove de dez acessos locais no build, tabuleiro operável em até 2 s. Um relatório por recorte e versão, reaproveitando dados dos PGNs. Trocar filtro ou concluir análise invalida a versão certa | Teste de contagem de cálculos, relógios e ratings extraídos versus PGN, medição com base de referência e cache frio/quente | Nova. Sol `medium` para perfis e cache local, Luna `low` para medições | Abrir a sessão com Blitz selecionado e alternar para Rapid. Fora substituir SQLite ou contratar infraestrutura |
| **28 · #14, parte de #17.** Recuperar importação parcial e geração pendente sem duplicar dados. | Falha no terceiro mês preserva os dois meses gravados e permite retomar. Falha após análise repete apenas a geração. 01 atualiza uma vez ao esvaziar a fila. Identidade local vem da configuração única | `test_sync_service`, `test_analysis_worker`, HTTP simulado com 429, interrupção, reinício e reimportação | Nova. Sol `medium`. Luna `low` para mensagens e remoção do nome duplicado | Após uma partida, sincronizar e localizar o novo exercício sem reabrir o app. Fora login, nuvem e migração de usuários |
| **29 · #13 e #8.** Tornar o percurso diário utilizável em tela estreita e por teclado. | A 390 px, sem rolagem horizontal da página, com Final, Derrotas e Sincronizar acessíveis. Foco restaurado ao voltar, gráfico operável sem hover, lance legal por teclado, aviso de resultado acessível e contraste de texto pequeno ≥4,5 para 1 | Navegador em três larguras, teclado, promoção, PT/EN, barra recolhida, leitura manual dos avisos | Nova. Luna `low` para CSS e semântica, Sol `medium` para entrada legal de lances | Completar um treino sem mouse e consultar um capítulo com cabeçalho compacto. Fora aplicativo nativo e redesign geral |
| **30 · #2, #3, #9.** Treinar o reconhecimento do erro adversário e registrar a hipótese do jogador. | Alternar erro rival e lance normal sem expor o tipo. Registrar candidata, réplica e anotação opcional separada do tema do motor. Reabrir três casos. Recuperar uma falha após dois outros itens sem pontuar retenção | Testar o lado que errou, controle legal, salvamento opcional, retomada e repetição imediata | Nova. Sol `medium`, Luna `low` para o caderno | Rever três lances e corrigir uma hipótese própria. Fora diagnóstico psicológico automático e pareamento sofisticado |
| **31 · #9.** Intercalar posições semelhantes com respostas diferentes e reservar uma posição inédita. | Duas revisões, duas decisões recentes e um controle quando houver material. O par vem de partidas distintas e a diferença é confirmada pelo motor. Descartar par ruim não dá crédito. A posição reservada não aparece antes do teste | Seleção reproduzível, ausência de par, vazamento de posição, distribuição por jogo e equivalência de alternativas | Continuar 30 se as regras de controle foram aprovadas. Sol `medium` | Jogar um par e explicar por que a mesma ideia falha no outro tabuleiro. Fora geração de posições artificiais e classificação por aprendizado de máquina |
| **32 · #10.** Rejogar decisões que antecederam apuro em blitz com o saldo real. | Separar 3+0, 3+2 e 5+0, reproduzir três momentos e medir saldo no lance 25 quando existente. Ignorar relógios ausentes e pausar ao perder foco | `test_pgn_parser`, `test_game_drawer_and_clocks`, relógio simulado e pausa em segundo plano | Nova. Sol `medium`, Luna `low` para controles | Rejogar uma derrota por tempo e comparar com uma sem apuro. Fora aconselhamento durante partidas em andamento |
| **33 · #2, #11.** Distinguir entrada em final, oscilação e conversão antes de selecionar exercícios. | Na referência, 26 vitórias em 33 entradas superiores e quatro salvamentos em 24 inferiores. Os 18 finais que cruzaram os dois extremos não duplicam a categoria de entrada. Marcar vantagem sustentada em duas decisões | `test_phase_classifier`, `test_weakness_report`, casos de troca de damas, oscilação e fase curta | Nova. Sol `medium` | Conferir duas entradas de final na própria partida. Fora mudar o classificador histórico e jogar contra o motor |
| **34 · #11.** Jogar quatro a oito decisões de conversão ou resistência a partir de um final próprio. | Começar pela 2692, preservar repetição e regra dos 50 lances, aceitar finais antecipados e localizar a primeira perda de controle. Permitir repetir pelo lado inferior | Motor simulado, mate, afogamento, promoção, repetição, 50 lances e interrupção da sessão | Continuar 33. Sol `medium` com o contrato de histórico da 25 | Jogar o mesmo final pelos dois lados. Fora declarar vitória forçada com base apenas em centipeões |
| **35 · #15.** Adaptar a escolha de exercícios mantendo estável a série histórica. | Metas por ritmo, revisão por blocos, dificuldade condicionada a oportunidades e confirmação do motor. Simular 1600, 1800, 2000 e 2200 sem alterar a contagem fixa de 15 pp. Distinguir aprovação, retenção e uso real | Regras com amostra pequena, retirada de uma partida, mudança de faixa, versão antiga e raridade de quedas | Nova. Sol `medium` para regras já especificadas, Luna `low` para controles | Comparar duas prescrições sobre o mesmo histórico e verificar se a dificuldade faz sentido. Fora presumir um estilo por rating |
| **36 · #16 e complemento de #15.** Comparar somente decisões semelhantes dos adversários encontrados. | Mesmo controle, faixa do PGN e perspectiva de quem joga. Reproduzir na referência rapid 1500–1699 os 74/623 contra 58/617 em 90 jogos. Intervalo por partidas pareadas inclui zero e a UI informa incerteza. Faixa sem dados fica vazia | Testes com cores invertidas, adversário repetido, reamostragem de semente fixa, ausência de rating e zero exposição | Continuar 35 se o recorte estiver estável. Sol `medium` | Abrir a faixa própria e uma faixa futura sem amostra. Fora percentis globais e equivalência automática entre Lichess e Chess.com |

## O que não entra no mês e por quê

| Saldo da análise | Motivo para adiar e condição para retomar |
|---|---|
| **#3 e #7 completos** · jogar pela outra cor na variante criada, confirmar equivalência, aprofundar sob demanda e preservar IDs na reanálise | Exigem histórico e cache confiáveis. Priorizar 25 se uma boa alternativa for rejeitada ou a comparação com o lance original limitar o aprendizado |
| **#8 completo e ajustes restantes de 03** · B50, filtros globais, volta à variante, teste histórico, alcance da cobertura e identificação de amostra isolada | O mês protege o caminho do novo foco de rapid. Levar os demais retornos e denominadores à 26. Conferir em 26 a criação sem catálogo como risco de integração da frente já aprovada, sem reabrir o construtor |
| **#6 completo e #14** · pré-cálculo, recuperação por mês e geração pendente | Medir após desacoplar 01. Antecipar 27 se o treino continuar lento e 28 se houver partidas recentes ausentes ou falha recorrente |
| **#13 completo** · teclado, responsividade e compactação geral | O uso principal é desktop. Falha que impeça usar o caminho novo entra na própria semana. A revisão transversal fica na 29 |
| **#9 e extensões de #2/#3** · controles pareados, caderno, treino específico de punição e repetição intercalada | Faltam tentativas independentes para testar se há memorização sem transferência. Priorizar 30–31 se os acertos em 04 subirem sem melhora nas partidas |
| **#10 e #11** · relógio de blitz e finais jogáveis | São experiências distintas. Retomar 32 se as bandeiras voltarem a predominar no blitz recente. Priorizar 33–34 se as perdas de vantagem persistirem após o ciclo de meio-jogo |
| **#15 e #16** · limiares dinâmicos, recomendações por força, metas independentes e comparação com pares | Fixar uma linha de base antes de mudar a dificuldade. Retomar 35–36 quando faltarem desafios ou houver dados comparáveis. Os recortes superiores ainda não têm amostra local |
| **Parte restante de #17 e produto comercial** | Guardar origem e versão nos eventos novos já é suficiente no mês. Centralizar o nome quando tocar na sincronização. Sem contas, cobrança, migração multiusuário, deploy, logo, revisão editorial geral ou nova expansão de Aberturas |
