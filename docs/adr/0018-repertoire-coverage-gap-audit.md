# ADR-0018: Auditoria Contínua de Cobertura Real (Gap Analysis) e Estatísticas Pessoais por Nó

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
Mesmo com o catálogo v2 em camadas (Sprint 17), o usuário ainda não tinha visibilidade quantitativa sobre quanto das suas partidas reais era efetivamente coberto por cada abertura — nem conseguia identificar em 1 clique quais desvios reais dos oponentes continuavam descobertos ou em quais posições ele próprio abandonava a preparação.

## Decisão
1. **Serviço local em batch (`backend/app/services/repertoire_coverage.py`):**
   - Constrói o grafo FEN da abertura (`user_expected` e `opp_covered`) a partir de todas as seções em `opening_trail_sections`.
   - Usa chaves rápidas `_fast_fen_key` (`fen.split(" ")[:4]`) para auditar `ply <= 16` (até o lance 8) sem instanciar `chess.Board` em cada lance das 1.420 partidas.
   - Separa desvios em **Opponent Gaps** (oponente saiu da árvore — priorizados por `games_count * (100 - user_score_pct + 25)`) e **User Leaks** (usuário saiu da própria preparação — ligados ao `target_section_id` correspondente).
   - Fornece `compute_hub_coverage_summaries` em leitura única para os cards do hub e `compute_section_step_personal_stats` para enriquecer cada lance de *Aprender* com histórico pessoal (`games_seen`, `win_pct`, lance mais jogado).
2. **Endpoint & UI:**
   - Novo endpoint `GET /api/openings/{opening_id}/coverage`.
   - `OpeningCoverageBanner.tsx` no detalhe da abertura com barra de cobertura, top 3 buracos reais com botão **`+ Cobrir no repertório`** (reaproveitando `POST /branches/expand`) e top 2 desvios do usuário com link **`Ver capítulo →`**.
   - Métrica `Cobertura` adicionada a `RepertoireCardsGrid.tsx` e badge discreto `.personal-stats-pill` em `OpeningLearnPanel.tsx`.

## Consequências
- **Positivas:** fecha o ciclo *partidas reais → diagnóstico de buracos → expansão em 1 clique → aumento mensurável de cobertura*.
- **Negativas / Trade-offs:** audita até o lance 8 (`max_ply=16`) para equilibrar precisão prática e performance instantânea.

## Alternativas Consideradas
- *Calcular cobertura consultando o Lichess Explorer online:* rejeitado porque a pergunta central é a cobertura do **próprio repertório** nas **próprias partidas** do usuário, que deve funcionar 100% offline e em milissegundos.