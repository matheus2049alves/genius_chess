# ADR-0012: Score Prático (MultiPV Seletivo) e Gerador Híbrido de *Crushing Lines*

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
Na Sprint 9 estruturamos a classificação por posição, rigor estatístico e o cache do Lichess Opening Explorer. Restavam dois diferenciais centrais do Lotus Chess ainda ausentes no Genius Chess:
1. O recomendador de aberturas sempre sugeria o lance `#1` do Stockfish (`MultiPV=1`), sem considerar que entre lances de avaliação objetiva praticamente equivalente (`<= 30 cp`), um lance costuma ter desempenho humano muito superior contra jogadores da mesma faixa.
2. O sistema só analisava erros do próprio usuário (`is_user_move = 1`), nunca minerando erros recorrentes dos **oponentes** para gerar linhas punitivas (*Crushing lines* / golpes) prontas para estudo e treino espaçado.

## Decisão
1. **MultiPV seletivo (`engine.py`):**
   - Adicionar `MultiPvCandidate` e `analyze_multipv(board, multipv=4)` em `ChessEngine`, `StockfishEngine` e `FakeEngine`.
   - O MultiPV é acionado **apenas seletivamente** (top recomendações do Nível 1 quando `use_explorer=true` e busca guiada na geração de golpes), nunca na fila de análise em massa.
2. **Score prático (`practical_score.py`):**
   - Entre candidatos a até `<= 30 cp` (ou `<= 2,5 pp ΔWin%`) do `#1` da engine, escolhe o lance com maior *win rate* humano suavizado (`(w + 0,5*d + 2) / (n + 4)`) no Lichess Explorer da faixa do jogador, exigindo amostra mínima `n >= 30`.
   - Para o perfil `system`, aplica bônus leve (`+1,0`) a lances sólidos/frequentes sem captura forçada (`freq_pct >= 10%`).
   - Sempre expor avaliação objetiva, *win rate* prático, tamanho da amostra `n` e faixa de rating.
3. **Gerador híbrido de *Crushing Lines* (`crushing_lines.py`):**
   - Persistência em tabela SQLite aditiva `crushing_lines` (`UNIQUE(side, trigger_fen_key, opp_blunder_uci)`).
   - **Fonte 1 (`user_games`, 100% offline):** erros reais dos oponentes (`is_user_move = 0`) nas aberturas do usuário com ganho `>= 10 pp Win%` e `>= 100 cp` (descartando posições já ganhas `> 82% Win%`), aproveitando primeiro `positions.pv_uci` cacheado.
   - **Fonte 2 (`lichess_explorer` / `hybrid`, sob demanda):** para até 10 posições-semente mais jogadas ou do repertório, testa respostas frequentes (`freq >= 5%`, `n >= 20`) usando cache/engine com orçamento limitado (`max_engine_evals = 24`).
   - Constrói linha punitiva de 2 a 6 meios-lances pós-erro (mais até 2 defesas alternativas) e explicação factual em português.
4. **Reaproveitamento do executor multi-lance no SRS:**
   - Cada golpe é treinável via `review_items(kind='opening_line', ref_id='crushing:<id>')` com `line_moves_uci = [opp_blunder_uci, *punishment_uci]`, permitindo que o `DrillsScreen` anime o erro do oponente automaticamente após 300ms e peça a refutação passo a passo.

## Consequências
- **Positivas:** recomendações Nível 1/2 mais práticas contra humanos, golpes diretamente relevantes para as aberturas já jogadas e 100% de reuso do motor SRS/tabuleiro existente.
- **Negativas / Trade-offs:** chamadas com `use_explorer=true` dependem do orçamento de rede/rate limit do Lichess, mas ficam cacheadas por 30 dias em `explorer_cache`.

## Alternativas Consideradas
- **Rodar `MultiPV=4` em todas as partidas analisadas:** descartado por multiplicar o custo de CPU em ~3–4x sem ganho fora de pontos críticos de abertura.
- **Criar um novo componente de treino separado para golpes:** descartado pois `rep_line:<id>` em `DrillsScreen` já executa linhas multi-lance com resposta automática.
