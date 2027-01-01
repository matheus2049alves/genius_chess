# Genius Chess · plano de melhorias para chegar a 2000

30 de dezembro de 2026 · versão Faça uma análise completa do Genius Chess como ferramenta — funcionalidades e UI/UX — e me entregue um plano de melhorias priorizado. Não altere código nesta sessão: é análise e proposta, não implementação.

Contexto de uso: sou o único usuário. Jogo no Chess.com (rapid ~1600, blitz ~1100), meta atual é chegar a 2000. A ferramenta existe pra me fazer melhorar de verdade: diagnosticar fraquezas, estudar aberturas, treinar. Avalie tudo por esse critério — o que me faz abrir o app todo dia e o que de fato move meu rating — não por completude de produto genérico.

Mas não limite a análise ao meu nível atual. Analise em três horizontes, com peso maior no primeiro:
1. Agora: melhorias e funcionalidades novas pra mim hoje, incluindo ideias do zero, sem gancho nas telas atuais — para cada ideia, o problema do meu jogo que ela ataca, como funcionaria no uso diário, o que reaproveita do banco/backend atual e o esforço. Nesta parte, não filtre por esforço: quero as ideias boas primeiro, a gente prioriza depois.
2. Evolução com o rating: a ferramenta deve evoluir conforme eu subo. O que no diagnóstico, nas métricas e nas recomendações está cravado pra minha faixa atual e quebra ou perde sentido em 1800, 2000, 2200? Como o diagnóstico deveria se recalibrar por faixa (fraquezas típicas de cada nível, comparação com pares do mesmo nível, limiares dinâmicos em vez de valores fixos)?
3. Produto no futuro: é uma possibilidade, não o objetivo agora. Só aponte decisões atuais que seriam caras de desfazer se um dia virar produto (ex.: premissas de usuário único espalhadas pelo código) e o que dá pra deixar preparado a custo quase zero. Não proponha construir nada voltado a mercado agora.

Método:
1. Leia o repo inteiro antes de opinar: backend (FastAPI, SQLite, Stockfish, sincronização com Chess.com), frontend (React + Vite + TypeScript + Chessground), docs e planos existentes. Se houver docs/guia-de-voz.md e documentos de análise/roadmap no repo, trate-os como decisões já tomadas.
2. Suba a aplicação localmente se possível e percorra as telas (01 Diagnóstico, 02 Partidas, 03 Aberturas, 04 Treino) como usuário: o que cada tela responde, em quantos cliques, onde trava, onde o dado exibido não leva a nenhuma ação.
3. Rode a suíte de testes e anote o estado dela.

Não re-proponha o que já está planejado ou decidido: evolução da aba Aberturas (árvore de repertório, construtor automático, arquétipos de estrutura, curadoria), passada de copy pelo guia de voz, logo, deploy. Se algo dessas frentes estiver mal resolvido no código atual, aponte como risco, mas o foco é o que ainda não foi pensado.

Analise, no mínimo:
- Funcionalidades: lacunas no ciclo diagnóstico → estudo → treino → revisão; uso dos dados que já estão no banco e não viram tela nem ação; qualidade e confiabilidade das análises (amostras pequenas, sinais fracos apresentados como certeza); o que falta pra acompanhar progresso ao longo do tempo, em qualquer faixa de rating.
- UI/UX: hierarquia e legibilidade de cada tela, consistência visual e de textos, estados vazios e de carregamento, feedback de acerto/erro no treino, navegação entre telas, uso no dia a dia (quantos cliques até treinar, o que aparece primeiro ao abrir), responsividade e acessibilidade básica.
- Base técnica só onde ela limita o produto: performance com o banco atual, pontos frágeis de sincronização/análise, dívida que vai travar as próximas funcionalidades ou a evolução por faixa de rating.

Entregue:
1. Um relatório em docs/analise-melhorias.md com: diagnóstico resumido (5 linhas); tabela de melhorias priorizadas (melhoria | tipo: funcionalidade ou UI/UX | horizonte: agora, evolução ou produto | impacto no meu jogo/uso | esforço estimado | evidência: arquivo/tela onde você viu o problema); seção de funcionalidades novas do zero; seção de evolução por faixa de rating; seção de portas a não fechar pro futuro; quick wins separados (impacto alto, esforço baixo); e o que você NÃO faria e por quê. Na priorização final, deixe claro o que é pra agora e o que é só não fechar a porta.
2. No chat, só o resumo: as 5 melhorias de maior impacto e a ordem que você recomenda atacar.

Seja específico e honesto: nada de recomendação genérica de dashboard. Cada melhoria precisa apontar o problema concreto que resolve neste app, com estes dados, pra este usuário — hoje e conforme ele sobe de rating.analisada `75354cf` · uso pessoal no Chess.com  
Assumo **2000 em rapid** como meta principal. Blitz tem outra linha de base e outro plano. Os últimos PGNs importados mostram 1614 e 1103, respectivamente. São os ratings registrados nessas partidas.

## Diagnóstico em cinco linhas

1. A prioridade é decidir melhor no meio-jogo. Em 60 das 77 derrotas de rapid, a primeira grande queda da sua avaliação ocorreu nessa fase.
2. Começaria por proteger posições jogáveis e calcular a resposta adversária. Em 108 de 124 quedas grandes perto do equilíbrio, você ficou pelo menos 1,5 peão pior.
3. Chegar ao treino leva um clique, mas o app perde o foco escolhido. Com Rapid selecionado, 10 dos 14 exercícios restantes vieram de partidas de blitz.
4. O progresso está superestimado. Um único 1.e4 avançou seis capítulos e a primeira tentativa de um exercício pode desaparecer do histórico.
5. O melhor motivo para voltar amanhã é refazer uma decisão de ontem e, depois de novas partidas, ver se o mesmo tipo de erro ficou menos frequente.

## Ordem de ataque

Os cinco primeiros itens formam uma entrega útil de ponta a ponta. A ordem considera impacto no jogo, frequência de uso e dependências. Os demais entram conforme o que as partidas seguintes revelarem. Esforço em **dias de uma pessoa** familiarizada com o projeto, incluindo testes, para a primeira versão útil. As estimativas se sobrepõem. Em evidências, os serviços ficam em `backend/app/services/` e as telas em `frontend/src/screens/`.

| Melhoria | Tipo | Horizonte | Impacto no jogo ou uso | Esforço estimado | Evidência |
|---|---|---|---|---|---|
| **1. Preservar a posição, o ritmo e o foco até o tabuleiro** | funcionalidade | agora | Muito alto. Recupera o clique de treino e impede que a fila substitua a tarefa escolhida | 2–4 dias | 01/02 → 04, `App.tsx`, `DrillsScreen.tsx:104–184`, `srs_service.py:1323–1465` |
| **2. Escolher o foco pelo tipo de decisão e pelas oportunidades recentes** | funcionalidade | agora | Muito alto. Inclui as quedas em posições equilibradas que o filtro Tática deixa de fora | 3–5 dias | `DashboardScreen.tsx:36–100,344–365`, `weakness_report.py:1070–1195`, `srs_service.py:241–277` |
| **3. Revisar sem pistas e calcular a melhor resposta do rival** | funcionalidade | agora | Muito alto. Treina a decisão que você precisa tomar sozinho na próxima partida | 5–9 dias | 02 abre no erro já explicado, `GamesScreen.tsx:157–191`, `variationTree.ts`, `DrillsScreen.tsx:347–429` |
| **4. Corrigir o que conta como aprendizado e o que volta amanhã** | funcionalidade | agora | Muito alto. Impede avanço por lance trivial e resgata erros que hoje voltam para o fim da fila | 3–5 dias | 04, `review_logs`, `srs_ingame_credits`, `srs_service.py:605–767,1854–1918` |
| **5. Medir retenção e reincidência em blocos de partidas** | funcionalidade | agora | Alto. Decide se vale repetir o tema, subir a dificuldade ou mudar o foco | 3–6 dias | 01 mostra ▲ 0,0 pp, `weakness_report.py:1528–1545,1596–1652`, `routers/analytics.py` |
| 6. Abrir o treino enquanto o diagnóstico atualiza e eliminar cálculo duplicado | UI/UX | agora | Alto para uso diário. Evita esperar até 17 s vendo o ritmo errado | 0,5–1 dia para desacoplar, 2–4 para pré-calcular | 01, `DashboardScreen.loadData`, `recommender.py:226`, `pgn_parser.py` |
| 7. Confirmar com o motor só as posições que vão ensinar algo | funcionalidade | agora | Alto. Evita exigir uma solução instável e sustenta a explicação da resposta adversária | 2–4 dias | `analysis_worker.py:112–151`, `routers/analysis.py`, `positions.pv_uci` |
| 8. Abrir a mesma amostra e retornar ao mesmo ponto | UI/UX | agora | Alto. Torna auditáveis os números e preserva a sessão ao consultar uma partida | 2–4 dias | 01 B50 → 02, `App.tsx`, `routers/games.py:80–120`, `GamesScreen.tsx:315–320` |
| 9. Misturar decisões parecidas com respostas diferentes | funcionalidade | agora | Alto. Testa se você reconhece quando atacar, defender ou manter a tensão | 5–10 dias | `move_explainer.py`, 279 posições críticas distintas de rapid, `game_moves` |
| 10. Treinar o relógio de blitz em partidas suas | funcionalidade | agora | Alto em blitz, secundário para 2000 rapid. Ataca as derrotas por tempo | 3–5 dias | 01 Relógio, `pgn_parser.py`, `weakness_report.py:1113–1125` |
| 11. Jogar até estabilizar a vantagem ou salvar o final | funcionalidade | agora | Médio a alto. Treina execução além do primeiro lance | 6–12 dias | 01 Final, `opening_sparring.py`, `engine.py`, partida 2692 |
| 12. Exibir ajuda, erro, salvamento e próxima revisão sem ambiguidade | UI/UX | agora | Alto. Evita sair antes de registrar e separa dica de acerto independente | 1–2 dias | 04, `DrillsScreen.tsx:438–508,887–960`, `OpeningTestPanel.tsx:195` |
| 13. Manter filtros, sincronização e tabuleiro operáveis em tela estreita e por teclado | UI/UX | agora | Alto no celular e para navegar sem mouse, menor no Edge desktop | 2–4 dias | 02 e 04 a 390 px, `app.css:612,1561`, `ChessBoard.tsx`, `MovePhaseAccuracyChart.tsx` |
| 14. Sinalizar importação parcial e atualizar a recomendação ao terminar a análise | funcionalidade | agora | Médio. Faz a última partida entrar no treino sem precisar reabrir a tela | 1–3 dias | `sync_service.py`, `routers/sync.py`, `analysis_worker.py:507–530`, `App.refreshGlobal` |
| 15. Recalibrar prioridades, confiança e dificuldade por ritmo e faixa | funcionalidade | evolução | Alto quando cair a frequência de erros grandes. Preserva a comparabilidade | 4–7 dias | `infer_player_profile`, `getPhaseVerdicts`, `opening_systems.py:713`, `practical_score.py` |
| 16. Comparar oportunidades semelhantes com adversários de força próxima | funcionalidade | evolução | Médio. Distingue dificuldade da posição de fraqueza relativa quando há amostra | 3–6 dias | PGNs, `game_moves.is_user_move`, `lichess_explorer.py:44–64` |
| 17. Centralizar a identidade local e preservar a origem dos novos registros | funcionalidade | produto | Somente evitar retrabalho. Sem entrega comercial | Até meio dia ao tocar nesses pontos | `App.tsx`, `config.py`, `db/schema.sql`, `routers/sync.py` |

**Primeiro corte útil.** Entregar 1, a contagem básica de 2 e o registro da primeira tentativa de 4. Depois colocar o modo sem pistas de 3 em uso, confirmar as posições selecionadas com 7 e fechar 4 e 5. O restante de 3 pode crescer para cálculo de várias respostas. A medição começa junto com a primeira sessão, antes de existir uma visualização de progresso.

## O que as suas partidas sustentam

Analisei 1.422 partidas concluídas pelo motor, 89.856 meios-lances e 81.110 posições em cerca de 40 MiB. Das 175 de rapid, todas são 10+0. Das 1.247 de blitz, 1.195 são 3+0, 50 são 5+0 e duas são 3+2. Somar tudo dá 88% de peso ao blitz por partida. Em **Ambos**, mostraria os dois resultados lado a lado.

Chamo de **queda grande** a perda de pelo menos 15 pontos percentuais na transformação de avaliação usada por `engine.compute_win_pct_loss`, sempre na perspectiva de quem moveu. É uma escala do motor. Uma queda de 15 pp não equivale a 15% de derrotas pessoais nem prevê pontos de rating. Uso esse corte já presente em Partidas para permitir comparação. A primeira queda de uma derrota é um ponto de revisão, sem atribuir a ela a causa do resultado.

| Pergunta | Evidência de rapid | Decisão de treino |
|---|---|---|
| Onde começar? | 92 vitórias, 6 empates, 77 derrotas. Primeira queda nas derrotas em abertura 11, meio-jogo 60, final 2 e nenhuma 4. No meio-jogo, 237 das 279 quedas estão nos lances 11–30, que também concentram 2.544 das 3.214 decisões | Buscar exemplos primeiro nessa janela. Manter fase por posição. O volume sozinho não demonstra uma fraqueza especial no lance 21 |
| Qual decisão custa caro? | Com avaliação inicial entre −1,50 e +1,50, 124/1.133 decisões de meio-jogo tiveram queda grande em 71 partidas. Em 108 delas a avaliação final foi ≤ −1,50. Em 74 das 124 o rival jogou a primeira resposta do motor | Pedir a melhor resposta rival antes de aprovar a escolha. Incluir erros que o adversário deixou passar |
| E quando o adversário erra? | Em 273 decisões de meio-jogo logo após uma queda grande do rival, você devolveu ≥15 pp em 61, distribuídas por 49 partidas. Nas 60 partidas recentes foram 20/84 | Alternar defesa com exploração de oportunidades. As categorias podem se sobrepor |
| O problema é pressa? | 266/279 quedas do meio-jogo ocorreram com ≥120 s após o lance. Com essa reserva, foram 42/880 decisões em até 3 s e 224/2.205 acima de 3 s. Só 3 quedas com menos de 30 s | Testar se faltou calcular a réplica. Lances difíceis também consomem mais tempo. Esses dados não justificam mandar pensar mais em todo lance |
| E o blitz? | Em rapid, 5/77 derrotas por tempo. Em blitz, 275/615, mas só 2 das 17 derrotas nas últimas 30 de blitz | Oferecer exercício específico de relógio em blitz e verificar se o padrão persiste antes de priorizá-lo |

### Por que o foco atual deixa passar justamente esses erros

- **Três contagens para o mesmo problema.** No meio-jogo de rapid, o cartão conta 317 lances com perda ≥200 centipeões (cp), o gráfico e Partidas contam 279 com queda ≥15 pp e só 248 satisfazem ambos. O botão Próximo erro usa 12 pp. O selo ainda pode dizer “Chance perdida”. Manter 12 pp para explorar, com um nome próprio, e usar o mesmo conjunto de 15 pp do resumo até a lista. Exibir cp como detalhe.
- **Tática significa vantagem anterior.** O foco de meio-jogo envia `tactic`, que exige pelo menos +2,00 antes do lance e queda ≥14 pp. Aplicando as regras do gerador às 279 quedas, 117 seriam Tática e 162 Capivarada. **Todas as 124 perto do equilíbrio ficam fora de Tática.** Mesmo corrigindo a navegação, o filtro continuaria ensinando só parte do problema.
- **A vantagem pode continuar ganha.** Das 217 “chances perdidas” do meio-jogo pela regra +200/150 cp, 103 terminam ainda em ≥+1,50. Separar vantagem reduzida, vantagem perdida e virada para inferioridade. Não somar as três como pontos perdidos.
- **O mesmo final pode contar dos dois lados.** A tela mostra 33/47 conversões e 11/40 defesas. Entre 71 finais, 18 atingiram os dois extremos de ±1,50 em algum momento. Fixando a avaliação antes do primeiro meio-lance de final, são 26 vitórias em 33 entradas superiores e 4 salvamentos em 24 inferiores. Manter as oscilações como episódios separados. Confirmar vantagem sustentada por duas decisões próprias antes de prescrever técnica de conversão.
- **O perfil é uma hipótese.** O maior ACPL (perda média em cp por lance) vence a comparação entre fases de exposição e dificuldade diferentes. A faixa de 1,9 erros por partida aciona “cálculo tático sob pressão” e “Sistema / Baixa complexidade”. Nenhuma dessas regras observa pressão, complexidade ou preferência. A média de saída +0,69 tampouco absolve toda abertura. O foco precisa explicar qual decisão, quantas vezes e em quais partidas.

### Três posições para experimentar primeiro

Uso os IDs locais e a notação em português. As avaliações são do jogador, conforme o banco original.

| Partida e momento | O que aconteceu | Pergunta antes de revelar |
|---|---|---|
| 24008, vitória, brancas, Philidor | Após 9…Be7, 10.Cf1 em 1,2 s levou de +3,06 a +0,78. O motor indica 10.Bxf7+ Rd8 11.d4. Em 12.Bd5, −0,07 virou −2,80 após a decisão. O rival jogou …c6 | “O que mudou com …Be7?” Em outra sessão, “qual é a resposta a Bd5?” Testar 12.d4. A vitória esconde os dois momentos |
| 4113, vitória, brancas | 14.De2 permitiu …Da5+ e caiu de −0,02 a −3,83. Mais tarde 29.Dxg7, após 54,9 s, foi de +2,95 a −3,33 | Comparar a captura com 29.De4+ e calcular a melhor defesa preta. Um exemplo de erro mesmo com tempo investido |
| 2692, derrota, brancas | 37.Rd6 em 2,5 s com 232 s restantes permitiu …Tb6+. A avaliação passou de +3,40 a −6,18 | “Onde o rei fica exposto a um xeque de torre?” Jogar o final desde antes da decisão. O motor mais profundo mudou a preferência entre os candidatos |

## Agora · funcionalidades novas do zero

### A sessão que eu abriria amanhã

Na primeira dobra, manteria o foco e um único botão grande. Exemplo com os últimos 60 rapid, antes de aplicar qualquer intervenção.

> **Rapid · Antes de jogar, calcule a resposta mais forte do adversário.**  
> Em posições próximas do equilíbrio, 43 de 349 decisões de meio-jogo tiveram queda grande. Em 36 delas você ficou claramente pior.  
> **Treinar 5 posições** · cerca de 10 minutos · Ver as 26 partidas

Um clique leva à posição anterior ao lance. A primeira série traz duas revisões devidas, duas decisões recentes de partidas distintas e uma posição de controle em que o lance natural funciona. Se faltar material de uma categoria, completar com outras partidas do mesmo ritmo ou oferecer uma sessão menor. Manter a meta de 15 e permitir continuar. Mostrar separadamente o motivo de cada revisão **depois** de responder.

Ao terminar, recuperar um erro sem ajuda após duas outras posições, mostrar o que volta no próximo dia local e levar uma pergunta para a próxima partida. Ao reabrir, retomar o item pendente ou oferecer a primeira partida nova ainda sem revisão. Se não houve partida, fazer a revisão devida e encerrar. Não exigir nova sincronização para estudar.

### Experimentos de treino em ordem de valor pedagógico

São opções independentes de investimento. O esforço inclui apenas a primeira versão de cada experiência. As ideias mais caras continuam na lista.

| Ideia e problema concreto | Como funcionaria no dia a dia | O que já existe e o que falta | Esforço |
|---|---|---|---|
| **Revisão sem pistas depois de jogar.** A seta e o melhor lance de 02 entregam a solução antes de você pensar | Ao importar, escolher uma partida recente, inclusive vitória. Mostrar até três posições antes da decisão, ocultando resultado, barra, selos, lance jogado e linha futura. Registrar candidato e resposta prevista. Só então comparar com a partida e abrir a análise livre | `key_moments`, `fen_before`, relógios, árvore de variantes e Chessground. Persistir tentativa, posição revisada e ponto de retorno. Separar o modo livre já existente | 2–4 dias |
| **Qual é a pior resposta para mim?** Você ficou inferior em 108 das 124 quedas perto do equilíbrio | Escolher uma candidata, jogar pelo rival e enfim encontrar a continuação própria. Se a candidata falhar, executar a refutação no tabuleiro. Se acertar por outro caminho, mostrar as duas linhas e aceitar equivalência estável | `StockfishEngine.analyze_multipv`, `/analysis/position`, `variationTree.ts`, `move_explainer`. Falta avaliar o ramo realmente escolhido e separar notas por decisão | 3–6 dias adicionais |
| **Posições gêmeas e lances de controle.** Saber que toda posição esconde um golpe vicia a busca. As 279 quedas de meio-jogo em rapid têm 279 FENs normalizadas distintas | Intercalar um erro e uma posição de outra partida com a mesma ameaça aparente em que a captura funciona, ou uma posição em que basta defender. Pedir a diferença decisiva. Reservar uma terceira posição inédita para a semana seguinte | Indexar FEN, material, casas atacadas, xeques, capturas, fase e temas já extraídos. Usar o motor para verificar o contraste. Permitir descartar pares ruins. Sem exigir repetição literal da posição | 5–10 dias |
| **O adversário acabou de errar?** Em 61/273 oportunidades você devolveu bastante avaliação imediatamente | Reproduzir o último lance adversário sem dizer se foi ruim. Misturar lances normais. Escolher entre punir, melhorar a posição ou evitar ameaça. Testar a resposta defensiva mais resistente do adversário | `game_moves` dos dois lados, avaliação antes e depois, animação do rival em 04 e MultiPV. Novo seletor de pares de meios-lances e exemplos de controle | 2–4 dias |
| **Caderno de decisões.** O motor vê o lance, mas não sabe se você deixou de considerar uma candidata ou calculou mal a continuação | Antes de ver a análise, marcar opcionalmente “não vi a ameaça”, “não considerei esse lance”, “parei de calcular cedo” ou “não sei”. Ao fim da semana, reabrir três casos e confirmar ou corrigir a hipótese | Guardar uma anotação curta por partida e meio-lance. Cruzar com tempo e tentativas. Etiquetas de `move_explainer` descrevem o tabuleiro e ficam separadas da causa informada | 1–3 dias |
| **Conversão e resistência a partir de partidas próprias.** Acertar um lance de final ainda deixa muito a executar | Da partida 2692 ou de uma vantagem desperdiçada, jogar mais 4–8 decisões contra respostas plausíveis e uma defesa forte. Repetir pelo lado inferior. Mostrar o primeiro momento de perda de controle e testar novamente dias depois | Reaproveitar motor interativo, orientação, promoção e execução de linhas. Adaptar a lógica do sparring fora da abertura. Preservar histórico de repetição, regra dos 50 lances e terminais. Se o resultado não for demonstrável, avaliar estabilidade e explicar a incerteza | 6–12 dias |
| **Orçamento de tempo em blitz.** As 275 derrotas por tempo não dizem onde se gastou o relógio | Reconstituir três decisões anteriores ao apuro. Rejogar um trecho com o saldo e incremento do PGN. Comparar qualidade e tempo com a primeira passagem. Medir quantas vezes chegou ao lance 25 com reserva e quantas bandeiras caíram em posição ainda jogável | `%clk`, `TimeControl`, `Termination`, PGN e avaliações. Novo cronômetro, pausas fora de foco e cálculo por controle. Separar 3+0 e 5+0 | 3–5 dias |
| **Experimento pessoal de 30 partidas.** A precisão global oscila sem orientar o estudo | Escolher uma regra por ciclo, como calcular a réplica antes de capturar. Revisar exemplos novos semanalmente e, após o bloco, manter, trocar ou aumentar a dificuldade conforme a taxa de reincidência | Histórico de partidas, `review_logs`, testes de seções e serviço de snapshots. Acrescentar início, população, definição da métrica, denominadores e tentativas inéditas | 3–6 dias |

### Como escolher o próximo exercício

1. Fixar o recorte da sessão. Um clique explícito em um lance prevalece sobre a fila. Revisões atrasadas do ritmo selecionado vêm antes de novidades. Cursos sem ritmo podem ter lugar reservado e identificado. Uma posição comum a dois ritmos deve exibir o exemplo do ritmo solicitado.
2. Para definir o tema, comparar erros por oportunidade, número de partidas distintas, gravidade e recorrência em dois blocos. Separar posição equilibrada, vantagem, defesa e resposta após erro rival. Escolher um tema principal por episódio para evitar dupla contagem. Reservar a maior prioridade para a primeira queda relevante ainda recuperável e limitar a um exemplo por partida na primeira série.
3. Para definir a posição, misturar exemplos recentes, um controle e casos de alta incerteza do aluno. Excluir decisões forçadas sem escolha, análises instáveis e quedas que mantêm vitória trivial. Não confundir um lance diferente do primeiro do motor com erro. A resolução de `pos:` em `srs_service.py:782–815` hoje aceita toda divergência com o melhor lance e escolhe a mais recente, mesmo que a perda seja mínima.
4. Na primeira semana, deixar a seleção explicável com o motivo, a data e um caminho para ver a partida. Se o usuário marcar “já sei” ou “posição ruim”, não computar acerto. O exercício vale se a próxima situação parecida for resolvida sem a pista.

## Percurso das quatro telas

Contagem a partir de 01 já aberta, sem incluir rolagem ou movimentos no tabuleiro. Testei em Edge com mouse simulado. Os estados que não provoquei estão identificados como leitura do código.

| Tela | Pergunta respondida e caminho observado | Onde trava e qual mudança valeria o espaço |
|---|---|---|
| **01 Diagnóstico** | Zero cliques para rating, meta, foco e comparação das fases. Um para treino, um para ver uma partida a partir do erro | O título e o rating têm ótima leitura em desktop. A página chegou a 3.200 px de altura a 1440 px, com casos individuais depois da tabela de aberturas. Colocar dois exemplos junto ao foco. Tornar as barras 11–20 e 21–30 acessos às decisões correspondentes com número de oportunidades |
| **02 Partidas** | Um clique para a lista, dois para a revisão no primeiro momento crítico e três para pedir treino. Próximo erro, teclado, gráfico e análise livre ajudam a investigar | No teste, a partida 24008 abriu em 10.Cf1 já com seta, alternativa e punição. O botão Treinar abriu **46… da partida 637**. Oferecer “Resolver antes de ver” e preservar partida, variante e ponto da lista ao voltar |
| **03 Aberturas** | Um clique para o repertório, dois com Continuar para o capítulo e três para Testar se sei. Meus erros, Ideias, Golpes e Sparring ficam acessíveis no detalhe | O painel de foco organiza bem as opções. No capítulo da Francesa o tabuleiro começou perto de 747 px de altura em 1440×900. Após selecionar capítulo, recolher o resumo e manter um caminho visível para voltar. O retorno de 04 deve reabrir a seção de origem |
| **04 Treino** | Um clique pelo menu ou pela recomendação. No desktop há posição, orientação, linha anterior, dica e revelação juntas. Uma confirmação após resolver registra o exercício | O exercício anuncia o lance errado antes da tentativa e a categoria pode revelar o objetivo. Oferecer a versão sem pistas. Ao errar, deixar jogar a punição e distinguir acerto posterior de acerto independente. Ao sair, preservar a tentativa e o retorno |

### Falhas reproduzidas que alteram o estudo

- **O foco se perde inclusive no build de produção.** Ao clicar em Iniciar treino de hoje, houve uma requisição com `kind=tactic` e outra sem categoria. O controle terminou em Todos. Ao treinar 10.Cf1, `POST /reviews/focus` retornou 200 e duas cargas diárias competiram. `onKindConsumed` volta a `all`, `onFocusConsumed` limpa o item e os efeitos disparam de novo. Em erro, `handleFocusDrill` também redireciona silenciosamente para a sessão comum. Manter uma única intenção até o tabuleiro confirmar a posição, ignorar respostas antigas e oferecer nova tentativa se falhar.
- **Rapid e Blitz receberam os mesmos 14 itens em Todos.** Havia 1/15 concluído, 4 revisões vencidas e 13 itens de abertura no lote. Cinco exemplos pertenciam à mesma partida de blitz 1285, de 1º de janeiro. A seleção aplica ritmo só aos novos `move:`, depois das revisões e dos `pos:` ordenados por ID. Filtrar todas as origens antes do limite, diversificar partidas e ordenar pela data de jogo. O contador diário pode continuar global, desde que indique o escopo.
- **O recorte se perde entre 01, 02 e 03.** A família B50 de pretas em 01 tinha 42 jogos. O clique filtrou `games.eco = B50` e trouxe 10. Em 03 o sistema Siciliana tinha 49. São agrupamentos diferentes. Levar a consulta original ou os IDs com cor, período, ritmo e critério. Em 02, Empates exibiu só um dos seis rapid porque o filtro roda nos primeiros 30. Se a página filtrada ficar vazia, o próprio Carregar mais desaparece. Aplicar resultado antes da paginação e mostrar o total correspondente.
- **Trocar o ritmo troca o rótulo antes dos dados.** Vi “175 partidas em Blitz” até chegarem as 1.247. Dentro da Francesa, trocar para Blitz manteve sete partidas e faixa 1400–1600–1800 sem recarregar o detalhe. `OpeningsScreen.tsx:83–111` recarrega a página principal quando nenhuma abertura está selecionada. Associar cada resposta ao filtro e impedir ações no recorte anterior durante a atualização.
- **Acerto e erro no tabuleiro.** Na 637, joguei 46…Bc1, recebi a perda de 40% e pude tentar de novo. Após 46…Db1+, vieram confirmação, refutação e apenas a opção de voltar amanhã. Bom bloqueio de Fácil. O log temporário gravou `correct=1, quality=1`. Isso registra o desfecho e perde o erro inicial. Mostrar “resolveu na segunda tentativa” e diferenciar “agendamento pendente” de “salvo”. Mostrar resposta promete retorno automático antes de Continuar gravar. Falha de rede na validação de alternativa pode virar “Não é esse”. Manter a tentativa sem penalidade se o motor não respondeu.

### Legibilidade, estados e acessibilidade

- **Manter** a folha clara, o verde, os números monoespaçados, a notação global e o contraste de hierarquia entre explicação e tabuleiro. Os títulos e setas cumprem funções distintas. Reservar a cor de alerta para o problema escolhido. O texto secundário `#7a7d72` sobre `#f8f5ee` tem contraste de cerca de 3,9 para 1 e há rótulos muito pequenos. Escurecer primeiro relógios, denominadores e instruções.
- **A 390×844**, a navegação ocupa aproximadamente 247 px, o botão do foco fica abaixo da dobra e `.side-foot` esconde Sincronizar até 820 px. Em 02 medi 486 px de largura de documento, com Derrotas cortado. Em 04 Final ficou fora do seletor e o feedback abaixo do tabuleiro. Deixar filtros quebrarem linha, reduzir o cabeçalho, manter sincronização acessível e mostrar a resposta ao lado da vez de jogar. Em 02, priorizar adversário, resultado, data e acesso à revisão em uma linha compacta.
- **Teclado e texto.** Preservar setas e Escape de 02, D e Espaço de 04, botões com `aria-pressed` e notação PT/EN. As linhas `tr` de 01 e 02 só têm clique, e o gráfico de faixas depende de passar o mouse. Usar ação focável, denominadores acessíveis sem hover, foco restaurado ao retornar e anúncio discreto do resultado. O componente `ChessBoard` não oferece entrada por teclado de um lance. Campo de notação com validação legal ajudaria sem entregar opções.
- **Estados vazios e falhas, pelo código.** Diferenciar banco vazio, análise em curso, filtro sem ocorrências, sessão concluída e erro de API. Em 01, um filtro vazio pode pedir sincronização mesmo com partidas no banco. Oferecer limpar filtros ou seguir com o último treino, conforme a causa. Em 02, manter paginação disponível. Em 03, distinguir repertório vazio de cobertura ainda não auditada e cache local de consulta remota. Em 04, manter a opção existente de continuar após a meta e oferecer retomar um item interrompido. Uma falha nas recomendações não deveria apagar todas as métricas.
- **Consistência com efeito pedagógico.** Usar pp para diferença de duas porcentagens e explicitar estimativa do motor. Na tela 01, “acima da média” decorre de ACPL ≤35 sem média de comparação. Na 04, pedir dica ainda permite “Acertou de primeira”, enquanto em 03 a dica invalida a primeira tentativa. As datas de partida usam recorte da string UTC em alguns pontos e o contador diário usa data local. A 24008 é de 30/12 às 02h24 UTC, ainda 29/12 em São Paulo. Alinhar o dia exibido ao dia de estudo.

## Como saber se o estudo funcionou

### Corrigir a memória do treino

Na base original há **3.158 itens**, **18 testes de capítulos**, **um registro em `review_logs`** e **sete créditos**. São eventos diferentes. O histórico disponível não permite concluir que você usa pouco o app nem estimar retenção. Os testes de capítulo estão em outra tabela.

1. **Tentativa e conclusão separadas.** Registrar primeira jogada, correção, tempo ativo, dica, revelação, alternativa aceita, origem, versão da posição, data local e instante UTC. Em linhas, identificar a decisão que falhou. Gravar ao responder, com proteção contra dupla submissão. Manter a nota SM-2 para agendamento. Uma nova tentativa imediata não vale como retenção. A coluna `correct` antiga continua com a semântica original.
2. **Voltar amanhã de verdade.** `compute_sm2_next` zera `streak` no erro. A fila trata zero como novidade e prioriza centenas de `pos:` antes de `move:`. O vencimento também é calculado em 24 horas, de modo que uma revisão noturna pode faltar na manhã seguinte. Usar o histórico para separar “falhei” de “nunca vi”, ordenar vencidos por dia local e proteger itens com histórico nas rotinas de poda. A deduplicação de abertura apaga itens com sequência zero e o esquema permite apagar logs em cascata.
3. **Crédito pela decisão treinada.** Na 24008, uma Philidor, 1.e4 gerou seis créditos de uma vez, cinco da Francesa e um da Italiana. O laço de `credit_reviews_from_game` aceita qualquer lance da seção. Exigir a posição crítica estudada, a resposta correspondente ou equivalente confirmada e uma partida posterior ao estudo. Usar `critical_ply_offset` mais a primeira decisão própria discriminante e deduplicar a evidência por partida e meio-lance. O sétimo crédito foi 2.exd5 na 4113. Conferir anterioridade antes de chamá-lo de retenção. O processamento das mais recentes primeiro pode, sem essa guarda temporal, dar crédito por uma partida antiga importada depois.
4. **Medir oportunidades, inclusive recaídas.** Contabilizar encontro posterior, acerto, erro e ausência de nova oportunidade. Sem reencontro, mostrar “ainda não apareceu”. Em meio-jogo, acompanhar o tema em posições inéditas separadamente de repetição exata. Manter o legado identificado sem recalcular notas retroativamente.

### Um placar que muda a próxima sessão

A comparação atual de 30 dias usa 116 dos 175 rapid contra o total que já inclui esses 116. A seta verde de 0,0 pp não dá uma decisão. O cálculo recente de capivaradas por jogo também divide por todas as partidas recentes e o histórico usa as que atingiram o meio-jogo. Há cinco linhas de snapshots de um único instante, com 20 partidas no agregado, sem ritmo nem versão. Nas linhas por ECO, `conversion_rate` guarda score de abertura e `blunder_rate` guarda erros por partida. O endpoint e a CLI existem. Não ligaria os pontos dessas linhas como uma série temporal.

**Exemplo calculado em dois blocos consecutivos, sem sobreposição**, por data de partida de rapid. Os blocos cobrem poucos dias de dezembro, portanto mostram forma recente.

| Indicador | 30 anteriores | Últimas 30 | O que faria |
|---|---:|---:|---|
| Quedas grandes por decisão de meio-jogo | 51/473 · 10,8% | 40/560 · 7,1% | Manter o treino e procurar repetição da melhora em outro bloco |
| Perto do equilíbrio | 27/178 · 15,2% | 16/171 · 9,4% | Ainda há 14 decisões recentes que terminaram em ≤−1,50 |
| Com ≥+2,00 antes de jogar | 16/169 · 9,5% | 22/285 · 7,7% | A frequência absoluta subiu, mas houve mais oportunidades. Evitar trocar o foco pela contagem bruta |
| Queda logo após erro grande rival | 14/42 | 6/42 | Testar com posições inéditas antes de considerar o tema resolvido |
| Rating mediano adversário | 1523,5 | 1565,5 | Contextualizar o resultado junto com cor, controle e rating próprio de cada PGN |

**Como acompanhar.** Fixar o próximo bloco de 30 rapid e o tema antes de começar. Usar como desfecho principal quedas grandes por 100 decisões de meio-jogo próximas do equilíbrio. Acompanhar também partidas afetadas, retenção sem ajuda após 7 e 21 dias, exemplos novos por tema e placar real (vitória 1, empate ½) contra expectativa por adversário. Visualizar rating por ritmo em paralelo. Uma média global de precisão pode subir pela composição das posições. Em 04, mostrar o que você lembrou. Em 01, mostrar se deixou de errar jogando.

**Regra de decisão proposta.** Se melhora só no exercício conhecido, trocar repetições por posições de contraste. Se os erros persistem também em exemplos inéditos, voltar à análise guiada de dois casos. Se a taxa cai em dois blocos com oportunidades comparáveis, reduzir a frequência e manter uma revisão espaçada. Sem exposição suficiente, prolongar o bloco. Evitar atribuir a subida de rating ao app sem evidência e não interromper um ciclo por uma série de vitórias.

## Evolução por faixa de rating

### O que já adapta e o que fica rígido

| Onde | Regra atual | Mudança conforme subir |
|---|---|---|
| `weakness_report.infer_player_profile` e 01 | Confiança por total de jogos em 10 e 30. Sistema com ≥1,5 erros/jogo ou ACPL ≥75. Outros ramos usam 50/55 cp, conversão 65%, até 1 erro e 0,6 chance/jogo. A tela usa 1,2, saída +25 cp e defesa 50% | Uma faixa de maior precisão pode receber sempre “estável” e um perfil de repertório que nunca muda. Estimar confiança por oportunidade e tema e mostrar resultados do próprio jogador em posições de diferentes complexidades |
| `weakness_report.py`, `move_judgment.py`, `srs_service.py`, `variationTree.ts` | Abertura 120 cp, erros 200 cp, chances +200/150, finais ±150, categorias SRS 12/14/15 pp, selos 5/10/15 pp com exceções. A análise livre replica só parte das regras | Manter uma série histórica fixa e um segundo critério de seleção adaptável. Não mudar o significado de um erro antigo ao ganhar 100 pontos. Compartilhar os critérios entre telas |
| `phase_classifier.py` e relógios | Fase monotônica por material, desenvolvimento e posições conhecidas. Limite usual de abertura até lance 12. Apuro em 30/15 s, reserva em 120/45 s e impulso em até 3 s | Manter a fase para comparação, mas identificar separadamente saída da preparação e primeira decisão independente. Usar saldo relativo, incremento e tempo típico para a dificuldade da posição |
| `opening_systems.py`, `recommender.py`, `practical_score.py` | Prioridade considera 52% e déficit contra expectativa. Amostras 3/5/10 em sugestões. Desempate prático com padrões de 30 cp ou 2,5 pp e 30 partidas, além de bônus para perfil Sistema | Associar a sugestão ao erro observado na saída e à frequência atual dos encontros. Testar sensibilidade do ranking a uma partida. Uma diferença pequena no Explorer não prova ganho pessoal |
| `resolve_elo_for_time_classes`, `lichess_explorer.py`, `theory_deviation.py` | Já existe rating dinâmico por ritmo. Ambos privilegia rapid, falta de rating pode cair em 1500. Três grupos próximos no Explorer, rapid com classical e blitz com rapid. Desvio individual usa o PGN histórico | Identificar faixa, origem, ritmo misto e data. As 147 entradas locais de cache eram 1400/1600/1800 em rapid/classical. Não usar essa amostra como referência de pares do Chess.com |
| `App.tsx`, `DashboardScreen.tsx` | Meta diária global 15, meta de rating única e barra iniciada em 1000. Salva a partir de 1000 e relê só a partir de 1200 | Manter a rotina, separar metas por ritmo e mostrar progresso desde o início do ciclo. Ao alcançar 2000, preservar o marco e só mudar a próxima meta por escolha sua |

### Hipóteses a testar, sem estereótipos de força

As faixas são pontos de revisão do plano. A base não contém seu jogo em 1800, 2000 ou 2200. Os temas posteriores são hipóteses pedagógicas para investigar quando houver ocorrências, sem afirmar prevalência populacional.

| Faixa no Chess.com | O que procurar primeiro | Métrica e adaptação |
|---|---|---|
| Blitz perto de 1100 | Decisões rápidas com peça exposta, xeques ignorados, consumo de tempo antes do apuro | Bandeiras por partida em 3+0, saldo ao entrar no apuro e quedas por decisão com reserva. Trechos cronometrados curtos somente se o bloco recente confirmar |
| Rapid perto de 1600 | Réplica não calculada em posição equilibrada e vantagem devolvida | Quedas ≥15 pp, transições de equilíbrio para inferioridade e resposta ao erro rival. Pedir candidata, réplica e continuação |
| Rapid perto de 1800 | Quando os erros grandes caírem, procurar ordem de lances, defesa ativa, trocas e escolhas após sair da teoria | Adicionar perdas de 8–15 pp confirmadas em posições disputadas, comparar duas candidatas e medir manutenção da vantagem nas próximas duas decisões próprias |
| Rapid perto de 2000 | Decisões difíceis sem tática evidente, profilaxia, transformação de vantagem e finais defendíveis | Segmentar pelo número de boas opções e diferença entre candidatas. Rejogar sequências com defesa resistente. Separar erros de cálculo de escolha de plano com anotação do jogador |
| Rapid perto de 2200 | Procurar imprecisões recorrentes em posições específicas, recursos únicos e eficiência do tempo em decisões críticas | Estudar episódios de várias decisões com adversários comparáveis. Só promover diferenças pequenas ao treino após confirmação em busca maior. Avaliar plano e defesa, aceitar várias linhas e pedir contraprova |

### Recalibração e pares com os dados disponíveis

- **Referência pessoal.** A cada 30 partidas de um ritmo, comparar com as 30 anteriores e usar até 90 anteriores como base de seleção. Ajustar por controle, força relativa e estado inicial da posição. Com pouca amostra, juntar estratos antes de reduzir a exigência. Não redefinir a dificuldade após cada oscilação de rating.
- **Corte adaptável para estudo.** Manter quedas ≥15 pp sempre elegíveis. Se faltarem exemplos, testar perdas abaixo disso que estejam no pior décimo das decisões comparáveis do histórico pessoal, com piso experimental de 5 pp, análise estável e recorrência. Excluir lances únicos legais e posições já decididas. Se houver muitos exemplos, priorizar os que mudam o resultado provável e têm mais incidência por partida. Nunca fabricar uma fraqueza só porque sempre existe um pior décimo.
- **Confiança por tema.** Como guarda inicial, com menos de 10 partidas distintas ou 30 oportunidades, mostrar exemplos e o denominador. Para recomendar mudança de rotina, exigir repetição em blocos distintos e estabilidade ao retirar uma partida. Usar suavização em direção à taxa pessoal e intervalos por reamostragem de partidas completas. Diferenciar um caso grave que merece treino de um padrão comprovado. Os limites são propostas a validar.
- **Pares locais já são possíveis.** Filtrei partidas em que os dois ratings do PGN estavam entre 1500 e 1699. Nas 90 de rapid, no meio-jogo com avaliação inicial entre ±1,50, você teve 74/623 quedas grandes (11,9%) e os adversários 58/617 (9,4%). Diferença de +2,48 pp, com intervalo exploratório de 95% de −1,63 a +6,36 pp, reamostrando 10 mil vezes as partidas em pares. Há motivo para treinar, mas a diferença é incerta. No blitz de 1000 a 1199, em 1.098 partidas, as taxas foram 689/5.968 (11,5%) e 942/6.491 (14,5%). Isso reforça a necessidade de separar ritmos.
- **Limite dessa comparação.** São seus adversários nas posições que vocês criaram juntos, com seleção por confronto e decisões correlacionadas. Nas janelas 1700–1899, 1900–2099 e 2100–2299 não há partidas rapid com ambos dentro da faixa. Conforme subir, recalcular com rating da data, mesma plataforma e controle, diferença de força, cor, complexidade e relógio. Usar faixa móvel de cerca de ±100 e declarar insuficiência quando necessário. Percentil de população exigiria uma amostra independente de partidas comparáveis, selecionada sem olhar resultado e processada com a mesma versão do motor. Adiar isso.

## Riscos nas decisões já tomadas sobre Aberturas

A estrutura de estudo já é extensa. Os pontos abaixo afetam a confiança no que foi estudado.

- **Progresso de conteúdo e desempenho real.** Contra Francesa mostrou 78% de trilha, 0/7 de cobertura e “aprovado 3/9”. No histórico, o teste da seção 21 foi 3/3. `OpeningTrailBar.stateLabel` combina o melhor numerador com o tamanho atual. Mostrar o denominador e a versão do teste realizado. Em 03, um teste perfeito já pode gerar “Dominado” e uma reprovação posterior pode preservar esse estado. Separar aprovação, retenção e uso em jogo. A cobertura encerra a verificação ao chegar a uma folha, inclusive antes do lance 8. Distinguir fim do material de cobertura integral.
- **Amostra e prioridade.** Em 01 a Francesa aparece com seis partidas e 50%, em 03 com sete e 43%. O primeiro recorte é por família/ECO e cor, o segundo por sistema. Uma única vitória a mais no grupo de sete mudaria o score em 14,3 pp se substituísse uma derrota. O foco por resultado final pode culpar a abertura por uma virada no lance 29. Exibir no próprio cartão quanto se perdeu **antes da saída**, junto de amostra e expectativa. A API já calcula suavização e Wilson, mas o foco de 01 usa o déficit bruto com desconto, e o intervalo está sobretudo no título da tabela. Wilson com empates valendo meio ponto é aproximação. Para score, preferir reamostrar os resultados por partida.
- **Recorrência e casos isolados.** Os quatro primeiros exemplos de abertura em 01 tinham uma ocorrência cada. `weakness_report.py:1381` admite um caso com ≥14 pp, enquanto `opening_courses.py` e `recommender.py` usam a exceção catastrófica de 300 cp em amostras mínimas. Guardar o caso isolado como exercício e trazer o selo já existente para 01. Não usá-lo como justificativa para mudar repertório.
- **Risco de integração.** No caminho sem molde, `ensure_opening_with_trail` chama `_build_starter_sections`. A chamada a `build_hybrid_starter_sections` que encontrei está em teste. A expansão existente é outro fluxo. Ao validar a frente já aprovada, conferir uma criação real sem catálogo. Não abri uma nova frente de construção, estrutura ou curadoria.

## Base técnica que interfere no estudo

| Achado | Consequência prática e menor intervenção útil |
|---|---|
| **Espera na entrada.** Medições locais isoladas de `/analytics/weaknesses` deram 1,16 s em rapid, 7,39 s em blitz e 8,52 s em ambos. Recomendações de rapid levaram 1,40 s. No build de produção, o par de requisições de 01 terminou em 2,80 s em rapid e 17,24 s na troca para blitz. A sessão diária isolada de rapid levou 0,34 s | `Promise.all` espera as duas rotas, `recommender` reconstrói o relatório e o serviço relê PGNs e percorre lances. Adiar recomendações, usadas como alternativa quando faltam erros agrupados. Compartilhar o relatório por filtros e versão da base. Extrair relógios e ratings uma vez na ingestão. Servir a última sessão identificada enquanto recalcula. Medir novamente em dez aberturas, com meta proposta de tabuleiro disponível em até 2 s em pelo menos nove |
| **Cache sem profundidade ou versão.** 71.879/81.110 posições têm `pv_uci` nulo. Das 279 posições anteriores às quedas grandes de meio-jogo em rapid, só seis tinham variante principal armazenada | Um melhor lance isolado ainda pode existir. O worker e a rota interativa reutilizam avaliação existente mesmo sem continuação. Reanalisar sob demanda os dois lados dos exercícios selecionados, com orçamento comum, versão do motor, profundidade atingida e confirmação de alternativas. Guardar resultado histórico separado da nova análise. Não prometer uma sequência explicativa onde só há um lance |
| **Reanálise pode romper a ligação com o treino.** `analysis_worker.py:270` remove e reinsere os lances. Há 2.520 referências `move:<id>`, sem órfãs na inspeção | Preservar chave por partida e meio-lance ou atualizar os registros mantendo IDs antes de qualquer reprocessamento. Diferenciar posição equivalente para repertório da história necessária a repetições e finais. `normalize_fen_key` conserva quatro campos e o motor usa cópias sem pilha |
| **Sincronização com resultado parcial.** O cliente já tenta novamente em 429 e 5xx, e a importação é idempotente. A UI solicita 12 arquivos mensais por vez. Há commit a cada mês e enfileiramento depois do sucesso geral | Uma falha tardia pode deixar meses gravados sem análise imediata. Mostrar quantidade importada, descartes inválidos e último mês concluído. Retomar a partir dele, priorizar o mês corrente e permitir conferir o anterior. Ao terminar a fila, invalidar o relatório uma vez. Hoje o polling atualiza a lateral e o contador de atualização da tela muda no sync |
| **Análise pronta não garante exercício criado.** O worker marca a partida como concluída antes do crédito e da geração. Uma exceção posterior vai para `last_error` e a fila normal busca pendentes ou erros | Mostrar “analisada, treino pendente” e repetir a geração de forma idempotente. Manter a prioridade de rapid, a recuperação de tarefas interrompidas e o motor interativo separado |

**Teste de estabilidade que fiz.** Ordenei as 279 quedas de rapid no meio-jogo por partida mais recente e lance crescente, selecionei uma a cada 14 começando pela primeira e rodei Stockfish 17.1 local em profundidade 16 antes e depois de cada decisão. Em 19/20 a queda continuou ≥15 pp. Em três mudou a primeira escolha. Fora da amostra, na 2692 o motor passou de 37.Rd5 para 37.Th6, mantendo 37.Rd6 como erro grave. Isso sustenta treinar o problema e aceitar candidatos equivalentes. A amostra sistemática é pequena, contém apenas casos já sinalizados e não estima quantos erros ficaram de fora. Os padrões de configuração atuais são profundidade 14 e limite de 0,15 s. A profundidade efetiva das análises antigas é desconhecida.

## Ganhos rápidos de alto impacto

| Fazer primeiro | Esforço | Como verificar |
|---|---:|---|
| Impedir a segunda carga de sessão de substituir a posição ou categoria pedida | 0,5–1 dia | Na 24008, Treinar em 10.Cf1 abre brancas antes do lance 10, inclusive com respostas HTTP fora de ordem |
| Bloquear os seis créditos indevidos por prefixo comum para as próximas partidas | 0,5–1 dia | Reproduzir a Philidor em teste. Jogar 1.e4 não avança variantes da Francesa ou Italiana |
| Carregar o diagnóstico sem esperar o recomendador e preservar o rótulo dos dados ainda visíveis | 0,5–1 dia | Alternar Rapid e Blitz rapidamente. Nenhum instante mostra 175 como população de blitz. Falha do recomendador preserva a sessão |
| Mostrar quedas por oportunidades e retirar a inferência automática de pressão | 0,5–1 dia | Ver 279/3.214 com o critério de 15 pp e distinguir as três em apuro. Um clique deve explicar a população |
| Identificar dica e correção no feedback e só confirmar agendamento após gravação | 0,5–1 dia | Errar, corrigir ou revelar jamais exibe acerto independente. Interromper antes de Continuar não simula revisão salva |
| Mostrar o total original do teste e ocultar seta de tendência quando a variação exibida for zero | 0,5 dia | O 3/3 histórico da seção 21 não vira 3/9, e 0,0 pp aparece neutro |

## Produto no futuro · portas a não fechar

**Somente ao tocar no código correspondente.** Não reservar uma sprint para isso.

- `App.tsx` fixa o nome e o envia no sync. `config.py` repete o padrão, e a API aceita outro nome. Usar uma única configuração local, inclusive para chaves novas de preferência. Hoje trocar o nome sem separar a base pode misturar jogadores.
- `games` combina a identidade da partida com `user_color` e `game_moves` grava `is_user_move`. A unicidade por origem e ID externo impede representar duas perspectivas na mesma partida. Guardar a perspectiva explicitamente nos novos eventos e continuar preservando PGN e IDs externos. Manter avaliações canônicas na ótica das brancas. Adiar a separação física das tabelas.
- Repertório, revisões, créditos e snapshots são pessoais. Catálogo e avaliação objetiva de posição são reutilizáveis. Ao criar um evento novo, incluir a origem, uma referência ao perfil local e a versão da regra. Não colocar progresso pessoal no cache por FEN. Evitar novas chaves globais que embutam um único usuário ou ritmo.

## O que eu não faria

- **Outra expansão de Aberturas, logo, revisão editorial geral ou deploy.** São frentes decididas. O custo de oportunidade agora é deixar sem treino a maioria das quedas próximas do equilíbrio.
- **Mais gráficos ou uma nota única rumo a 2000.** O ganho vem da decisão de estudo que muda com os dados. A precisão pode melhorar com posições mais fáceis, e o rating recente depende também dos adversários.
- **Aumentar a meta, criar sequências obrigatórias de dias ou premiar créditos brutos.** Um único lance já mostrou como inflar progresso. Cinco decisões bem revisadas podem bastar naquele dia.
- **Reprocessar todo o banco, trocar SQLite ou introduzir um treinador generativo agora.** O problema medido envolve leitura redundante, referências frágeis e falta de continuação em posições específicas. Confirmar os exercícios selecionados resolve uma necessidade mais imediata.
- **Construir contas, infraestrutura comercial ou uma base externa de pares agora.** Os adversários locais já permitem uma primeira comparação honesta e o objetivo continua sendo melhorar o seu jogo.

## Escopo e verificação

- Percorri os 170 arquivos versionados, com leitura estrutural automatizada do conjunto e inspeção dirigida dos fluxos, além de `AGENTS.md` e da base local em modo de leitura. Considerei `CONTEXT.md`, os sete planos, ADRs e relatórios até a sprint 20, incluindo decisões posteriores que substituem planos anteriores. Não encontrei `docs/guia-de-voz.md` nem outro roadmap fora dessa documentação.
- Subi FastAPI e o frontend em portas alternativas, usando cópias temporárias do SQLite e do frontend. Percorri as quatro telas no Edge sem interface gráfica, em desenvolvimento e com o build de produção. Verifiquei 1440×900, 1366×768 e 390×844, com fontes externas bloqueadas durante os percursos. A largura estreita é emulação de viewport. Não houve teste em aparelho físico nem auditoria com leitor de tela. Tempos são observações locais, não percentis de produção.
- Não acionei sincronização externa nem consulta remota ao Explorer. A revisão automática de permissões rejeitou o comando de teste com o Explorer padrão pelo risco de envio de posições privadas. Com o Explorer desabilitado à força, 8 testes que dependem dos simuladores falharam e 68 passaram. Repeti a suíte intacta com banco temporário, dados sintéticos, credencial fictícia, URL do Explorer restrita ao localhost e simulações HTTP da própria suíte. **76 passaram em 19,67 s**, com um aviso de depreciação de `asyncio.DefaultEventLoopPolicy` em `python-chess` no Python 3.14. Sincronização e falhas remotas foram avaliadas por código e testes simulados.
- **Ruff passou. TypeScript e Vite compilaram.** Permanece o aviso de importação dinâmica e estática de `chess.js`. Não há script de testes de frontend em `package.json`. O primeiro teste de navegador que adicionaria seria 02 → Treinar → conferir partida, meio-lance e cor → errar → corrigir → reabrir a sessão. Os testes atuais de API passaram mesmo com a troca de posição observada na interface.
- Os cálculos usam PGNs e avaliações originais, sem alterar a base pessoal. Os blocos seguem `played_at` decrescente. Para a comparação de pares, reamostrei partidas com reposição mantendo os dois jogadores juntos, semente 17. Indicadores de relógio usam o saldo após a jogada conforme o parser do app. Não há inferência de causalidade nem previsão de ganho de rating.
