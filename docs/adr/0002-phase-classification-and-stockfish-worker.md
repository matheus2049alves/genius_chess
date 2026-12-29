# ADR-0002: Classificação de Fases e Worker Assíncrono do Stockfish

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
Com as partidas reais importadas no SQLite (Sprint 1) e o **Stockfish 17.1** instalado localmente em `/usr/games/stockfish`, precisamos classificar cada lance em **abertura**, **meio-jogo** e **final** com base no estado real do tabuleiro (não em número fixo de lances) e executar avaliações UCI sem bloquear requests HTTP do FastAPI.

## Decisão
1. **Classificador de fases monotônico (`phase_classifier.py`):**
   - Progressão estritamente monotônica: `opening -> middlegame -> endgame` (nunca retrocede).
   - **Final (`endgame`):** quando não há damas e o material não-peão total (ambos os lados, `N=3, B=3, R=5, Q=9`) é `<= 24`, **ou** quando o material não-peão total é `<= 18` (ex.: finais puros de dama / material muito baixo).
   - **Abertura (`opening`):** quando não é final e (`fen_key` pertence ao `opening_catalog`, ou `fullmove <= 12` com damas no tabuleiro, material não-peão `>= 48` e desenvolvimento incompleto).
   - **Meio-jogo (`middlegame`):** intervalo intermediário entre abertura e final.
2. **Convenção de pontuação e `cp_loss` (`engine.py`):**
   - Todas as avaliações armazenadas (`eval_cp`, `eval_before_cp`, `eval_after_cp`) ficam sob a **ótica das Brancas** (centipawns).
   - `mate_in` é preservado exatamente (ótica das Brancas; `0` em xeque-mate terminal) na tabela `positions`.
   - `cp_loss` é calculado sob a **ótica de quem moveu**, após *clamp* em `[-1000, +1000]`, garantindo `cp_loss >= 0` sem distorções extremas em mates forçados.
3. **Redução de chamadas ao Stockfish (`analysis_worker.py`):**
   - **Reuso de avaliação:** `eval_after` do lance `k` é reaproveitado como `eval_before` do lance `k+1`.
   - **Cache persistente em `positions`:** consulta por `fen_key` normalizada antes de invocar o Stockfish (acelera especialmente aberturas repetidas e transposições).
   - Posições terminais (xeque-mate ou empate) são resolvidas localmente sem acionar UCI.
4. **Execução assíncrona & testabilidade:**
   - Protocolo `ChessEngine` com `StockfishEngine` (via `chess.engine.popen_uci` assíncrono, `Threads=2`, `Hash=128`, `Lock` de serialização por instância) e `FakeEngine` determinística para testes automatizados.
   - `AnalysisQueueWorker` gerenciado pelo `lifespan` do FastAPI usando `asyncio.Queue` com deduplicação e reset de jogos presos em `'running'` no startup.

## Consequências
- **Positivas:** respostas HTTP continuam instantâneas durante análises em background; uso conservador de CPU/RAM; cortes drásticos no tempo de análise por partida e entre partidas semelhantes; testes rápidos sem depender do binário Stockfish.
- **Negativas / Trade-offs:** o worker padrão analisa uma partida por vez (suficiente para uso pessoal local); o *clamp* em `[-1000, +1000]` sacrifica granularidade entre mates longos/curtos apenas no cálculo de `cp_loss` (não em `positions.mate_in`).

## Alternativas Consideradas
- **Celery / Redis:** descartado por fugir ao escopo local sem infraestrutura externa.
- **Corte fixo por número de lances (ex.: 1–10 abertura, 11–30 meio-jogo):** descartado por classificar mal trocas precoces de damas e aberturas teóricas longas.
