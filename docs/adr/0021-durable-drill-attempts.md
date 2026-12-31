# ADR 0021 · Apresentações, tentativas e conclusões de treino

## Decisão

- Uma apresentação tem UUID próprio, UUID da sessão de treino e perfil local derivado da configuração. Guarda a origem, o ritmo solicitado, a ocorrência exibida e uma cópia do exercício com a versão de sua decisão. A sessão permite recuperar um exercício interrompido no mesmo navegador. Uma nova exposição ao cartão recebe outro UUID.
- Lances, dicas e revelações são eventos ordenados por apresentação. O lance guarda a FEN e o índice da decisão, a resposta, o veredito e a equivalência quando verificada. Uma falha de validação recebe veredito próprio. O servidor valida a posição congelada da apresentação.
- A chave de uma ação é apresentação e ordem. Repetir a mesma ação recupera o estado gravado. Uma ação diferente na mesma ordem gera conflito. A conclusão usa a apresentação como chave e grava o resultado, o log diário e o agendamento em uma transação SQLite com bloqueio de escrita. A resposta salva é devolvida em reenvios.
- A nota continua seguindo o SM-2. Correção após erro e revelação usam nota de falha. A classificação da apresentação guarda separadamente a primeira jogada e o uso de ajuda. A revisão nova vence à meia-noite local do dia calculado. Instantes de eventos são UTC.
- O reencontro em partida exige uma posição crítica comprovadamente estudada antes do início registrado no PGN. A evidência guarda o resultado por item e decisão. O avanço tem chave única por fonte, identificador externo e meio-lance, inclusive quando dois cartões concorrem pelo mesmo lance.
- A migração é aditiva. Os registros antigos de revisão, teste e crédito mantêm seus campos. A primeira tentativa antiga e a versão de um teste de capítulo legado ficam desconhecidas. A poda e a deduplicação consultam os históricos antes de apagar um item.

## Casos de falha

- Salvar um erro e recarregar recupera o mesmo cartão e a ordem seguinte. Duas conclusões concorrentes retornam o mesmo resultado.
- Uma falha entre gravar o agendamento e inserir o log reverte a conclusão inteira. Os eventos anteriores continuam disponíveis para nova tentativa.
- Uma partida importada fora de ordem ou sem início confiável não avança o cartão. Um lance incorreto em uma oportunidade posterior fica registrado. Um capítulo que não apareceu continua sem observações.
