# Plano de Evolução — Genius Chess (Sprints 9 a 11)

- **Data:** 2026-12-29
- **Objetivo:** Superar as lacunas de ensino de aberturas identificadas no benchmark do Lotus Chess, preservando a arquitetura 100% local (`FastAPI` + `SQLite` + `Stockfish` + `React/Chessground`), auditabilidade e transparência pedagógica.

## Visão Geral das Sprints

| Sprint | Foco Principal | Entregáveis Principais |
| :--- | :--- | :--- |
| **Sprint 9** | Classificação por Posição, Rigor Estatístico, Agrupamento por FEN & Lichess Explorer | Base local de posições (`opening_book_positions.json` + `opening_classifier.py`), `wilson_score_interval`, `bayesian_shrunk_score`, `elo_score_delta`, `opening_focus`, `repeated_opening_mistakes` agrupados por `fen_key`, tabelas `explorer_cache` e `game_opening_deviations`, cliente `LichessExplorerClient` com cache/fallback offline, detecção de desvio de teoria (`POST /api/games/{id}/theory-deviation`) e atualização de `DashboardScreen`/`GamesScreen` |
| **Sprint 10** | Score Prático (Win Rate Humano) & *Crushing Lines* ("Golpes") | `StockfishEngine.analyze_multipv` seletivo, desempate prático no `recommender.py` (Nível 1/2) entre lances de avaliação semelhante (`<= 30 cp`) com amostra e faixa de rating explícitas, tabela `crushing_lines`, gerador híbrido (`game_moves` dos oponentes + Lichess Explorer) com busca guiada de 4–10 plies, aba **Golpes** na tela de Aberturas e integração SRS (`crushing:<id>`) |
| **Sprint 11** | Drills Contextuais, Explicação Estruturada & Crédito em Partida Real | Prefixo completo da linha (`line_prefix_san`/`line_prefix_uci`) em `DrillsScreen`, helper local `move_explainer.py` (por que errou / por que o melhor funciona), alternativas aceitáveis via MultiPV/engine interativa, deduplicação por `fen_key` (`pos:<color>:<fen_key>`) preservando `streak > 0`, e crédito automático SM-2 ao acertar a posição em partida real |

## Princípios e Limites (O que NÃO copiar do Lotus)
- **Sem flashcards secos:** sempre exibir contexto/linha anterior até a posição do erro.
- **Sem memorização cega:** sempre acompanhar refutação, alternativa e explicação factual do "porquê".
- **Sem classificação opaca de transposições:** a abertura é definida pela `fen_key` mais específica alcançada, nunca apenas por header `ECO` cru.
- **Sem amostras pequenas enganosas:** todo `score_pct` é acompanhado de `n`, intervalo de confiança de Wilson e delta contra expectativa Elo.
- **Operação 100% utilizável offline:** o Lichess Opening Explorer é enriquecimento cacheado e sob demanda; na ausência de token/rede, o sistema cai graciosamente para a base local e as partidas do próprio usuário.

## Fluxo de Engenharia por Sprint
1. Registrar o ADR correspondente antes da implementação (`ADR-0011`, `ADR-0012`, `ADR-0013`).
2. Implementar backend e frontend com compatibilidade retroativa dos testes existentes.
3. Executar `pytest -v backend/tests`, `ruff check backend`, `npm run build` e smoke test real em `data/lotus.db`.
4. Publicar relatório de entrega em `docs/sprints/sprint-XX-report.md`.
