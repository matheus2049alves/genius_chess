# ADR-0008: Gaveta Lateral de Revisão de Partidas e Análise de Relógio (`%clk`)

- **Status:** Parcialmente substituído (UI substituída pelo [ADR-0010](0010-dedicated-games-review-screen.md); parser `%clk`, métricas `time_management` e contratos `/api/games` permanecem aceitos)
- **Data:** 2026-12-28

## Contexto
Embora o backend já expusesse `GET /api/games` e `GET /api/games/{game_id}`, o frontend não possuía nenhum ponto de revisão das partidas reais. Além disso, os PGNs já salvos em `data/lotus.db` carregam anotações `{[%clk H:MM:SS.s]}` e `[Termination ...]`, dados valiosos para diferenciar erros de cálculo de **impulsividade** e **apuro de tempo** sem precisar reanalisar partidas.

## Decisão
1. **Gaveta Lateral Reutilizável (`GameReviewDrawer`):**
   - Mantém a navegação principal enxuta (`01 Diagnóstico`, `02 Aberturas`, `03 Treino`) e adiciona o gatilho global **Partidas recentes** na sidebar, além de abrir diretamente no lance exato a partir de qualquer erro do Diagnóstico, Nível 1 de Aberturas, tabela ECO ou sessão de Treino.
   - Dois modos na mesma gaveta: **Lista de Partidas** (com filtro por ritmo/ECO) e **Revisão da Partida** (tabuleiro, gráfico `Win%` clicável, navegação `←/→`, botão **Próximo erro**, relógio por lance e atalho **Treinar esta posição**).
2. **Parser offline de relógio (`pgn_parser.py`):**
   - `extract_pgn_clocks_and_meta(pgn_raw)` lê `{[%clk ...]}` via `python-chess`, `[TimeControl "base+inc"]` e `[Termination ...]`, calculando `clock_left_sec` e `time_spent_sec` por lance (com tolerância a formatos inesperados).
3. **Classificação de lances por `ΔWin%` (`games.py`):**
   - `blunder` (`>= 15%`), `mistake` (`>= 10%`), `inaccuracy` (`>= 5%`), `good` (`< 5%`), `best` (`played_uci == best_uci`).
   - `key_moments`: lista cronológica dos plies do usuário com `win_pct_loss >= 12.0`.
4. **Bloco `time_management` no diagnóstico (`weakness_report.py`):**
   - **Apuro de tempo:** `clock_left_sec < 30s` (`rapid`) ou `< 15s` (`blitz`).
   - **Erro impulsivo:** erro grave (`win_pct_loss >= 15%`) jogado em `<= 3s` com mais de `120s` (`rapid`) ou `45s` (`blitz`) no relógio.

## Consequências
- **Positivas:** o usuário fecha o ciclo completo *Diagnóstico → Ver partida → Treinar posição* sem perder contexto; insights de tempo funcionam retroativamente sobre todas as partidas já importadas.
- **Negativas / Trade-offs:** parsing de PGN por partida exige cuidado de performance em lotes grandes, mitigado por paginação em `/api/games` e consultas em lote sem N+1.

## Alternativas Consideradas
- **Nova aba dedicada `02 · Partidas`:** descartada por escolha do usuário em favor de uma gaveta lateral contextual.