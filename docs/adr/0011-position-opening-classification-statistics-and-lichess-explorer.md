# ADR-0011: Classificação de Aberturas por Posição, Estatística Robusta e Lichess Opening Explorer

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
A comparação com o Lotus Chess e o uso real em `data/lotus.db` (1.417 partidas) evidenciaram quatro limitações na camada de diagnóstico e teoria de aberturas:
1. A classificação dependia quase exclusivamente do header `ECO`/`ECOUrl` do PGN, deixando transposições e aberturas em ECOs guarda-chuva sujeitas a fragmentação.
2. O `score_pct` por abertura era exibido sem intervalo de confiança (Wilson), sem *shrinkage* bayesiano e sem comparação com a expectativa Elo (`WhiteElo`/`BlackElo`).
3. Os erros no Diagnóstico eram exibidos por ocorrência isolada (`game_id + ply`) ou agrupados por `(fen_key, played_uci)`, sem unificar erros distintos na mesma posição normalizada (`fen_key`) nem ponderar recência.
4. O reconhecimento de `book` e a detecção de desvio de teoria ("saiu do livro") consultavam apenas as 44 linhas do catálogo curado, sem suporte a uma base humana por faixa de rating (Lichess Opening Explorer).

## Decisão
1. **Classificação por posição (`opening_book_positions.json` + `opening_classifier.py`):**
   - Indexar uma base curada local de posições de abertura (mais `opening_catalog.json` e eventuais `.tsv` Lichess em `backend/app/data/eco/`) por `fen_key` normalizada (4 primeiros campos do FEN).
   - Atribuir a cada partida a abertura **mais específica (maior ply)** encontrada até o ply 16, fazendo fallback seguro para ECO/nome do PGN quando não houver match.
   - Expor `get_static_opening_book_fens()` para enriquecer `_load_known_opening_fens` sem custo de rede.
2. **Estatística robusta e Foco de Abertura (`weakness_report.py`):**
   - Calcular intervalo de confiança de Wilson (`95%`), *shrinkage* bayesiano, score esperado por Elo (`1 / (1 + 10^((opp - user)/400))`) e `elo_score_delta`.
   - Ranquear `opening_focus` (top 3 aberturas prioritárias) ponderando frequência (`log1p(n)`), déficit contra esperado (ou `50%` sem Elo), `early_mistakes_per_game` e fator de confiança `n / (n + 5)`.
   - Agrupar erros de abertura por `(user_color, fen_key)` em `repeated_opening_mistakes`, consolidando lances errados distintos na mesma posição e ordenando por `impact_score = occurrences * avg_win_pct_loss * avg_recency_weight`.
3. **Lichess Opening Explorer cacheado e sob demanda (`lichess_explorer.py` + `theory_deviation.py`):**
   - Adicionar tabelas SQLite aditivas `explorer_cache` e `game_opening_deviations`.
   - `LichessExplorerClient` suporta `LICHESS_API_TOKEN` opcional, TTL configurável (padrão 30 dias), *rate limiting* conservador e fallback offline silencioso em erros `401`/`403`/`429`/rede.
   - Nenhuma chamada remota é disparada em `GET /api/games/{id}` ou `GET /api/analytics/weaknesses`; consultas remotas ao Explorer ocorrem apenas sob demanda em `POST /api/games/{id}/theory-deviation`.
   - Critério operacional de livro: com Explorer (`total_games >= 50`), lance é teórico se tiver `total >= 10` e `freq_pct >= 2.0` (ou estiver em `repertoire_lines`); no modo offline, usa o conjunto local de posições conhecidas.
   - Distinguir **novidade inofensiva** de **erro teórico** (`ΔWin% >= 8.0` ou `cp_loss >= 70`).

## Consequências
- **Positivas:** transposições caem na mesma família de abertura, amostras pequenas ficam explicitamente sinalizadas, o usuário vê onde realmente está abaixo do esperado para o seu Elo e pode inspecionar o lance exato de saída do livro com alternativas reais da sua faixa.
- **Negativas / Trade-offs:** o primeiro enriquecimento remoto de uma partida depende de token/rede do Lichess, mas fica cacheado por 30 dias em `explorer_cache`.

## Alternativas Consideradas
- **Consultar Lichess Explorer automaticamente em todos os `GET /api/games/{id}`:** descartado por adicionar latência externa e arriscar *rate limit*.
- **Substituir completamente o header ECO sem fallback:** descartado porque linhas raras ou desvios no lance 2 ainda precisam de rótulo legível.
