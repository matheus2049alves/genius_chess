# ADR-0006: Pipeline Automático Contínuo de Análise (Estilo Lotus)

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
Anteriormente, o botão **Analisar pendentes** enviava lotes manuais de 15 partidas (`limit=15`) para um único worker Stockfish, obrigando o usuário a acompanhar e reenviar manualmente centenas de partidas. Para uso diário (como no Lotus Chess), ao abrir o app ou sincronizar novas partidas, o sistema deve puxar e analisar **tudo automaticamente em background**, com priorização inteligente e controle simples de pausa/retomada.

## Decisão
1. **Enfileiramento automático no startup e pós-sync:**
   - `AUTO_ANALYZE_ON_STARTUP=true`: no `lifespan` do FastAPI, se houver partidas pendentes e Stockfish disponível, todas são enfileiradas imediatamente.
   - `AUTO_ANALYZE_AFTER_SYNC=true`: ao concluir `POST /api/sync`, se o worker não estiver pausado, todas as partidas pendentes entram na fila automaticamente (`auto_enqueued` retornado no response).
2. **Priorização da fila:**
   - Ordem padrão: `rapid` primeiro, depois `blitz`, depois outros ritmos; dentro de cada ritmo, `played_at DESC` (partidas mais recentes primeiro).
   - `limit=None` (ou `<= 0`) significa **todas** as partidas pendentes elegíveis (sem teto artificial de 15/200).
3. **Pool paralelo de Stockfish + SQLite resiliente:**
   - `STOCKFISH_WORKERS=2` instâncias independentes de `StockfishEngine` (cada uma com `Threads=2`, usando apenas 4 de 12 threads totais da máquina).
   - `PRAGMA busy_timeout=5000;` configurado em `init_db` e `get_db` junto ao modo `WAL` para evitar erros de lock em commits concorrentes.
4. **Geração incremental de drills:**
   - Assim que cada partida termina (`analysis_status='done'`), `generate_review_items_for_game` insere novos drills idempotentes imediatamente, sem precisar clicar em "Gerar novos drills".
5. **Pausa e Retomada explícitas:**
   - `POST /api/analysis/pause` e `POST /api/analysis/resume` controlam um `asyncio.Event` compartilhado entre os workers.
   - `GET /api/analysis/status` expõe `paused`, `concurrency`, `active_game_ids` e progresso detalhado `by_time_class` (`rapid` vs `blitz`).

## Consequências
- **Positivas:** experiência zero-fricção (abre o app ou sincroniza e o diagnóstico evolui sozinho), `rapid` analisado primeiro para feedback relevante rápido, drills surgem automaticamente e pausa/retomada mantém controle sobre CPU.
- **Negativas / Trade-offs:** uso contínuo moderado de CPU (~4 threads) enquanto houver fila pendente; facilmente pausável pela UI ou configurável via `.env` (`STOCKFISH_WORKERS=1`).
