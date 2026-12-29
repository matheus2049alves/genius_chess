# ADR-0016: Arquétipos de Estrutura de Peões e Elo Dinâmico por Ritmo

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
Mesmo após o redesenho da aba **03 Aberturas** (Sprints 12–15), duas limitações estruturais permaneciam:
1. O estudo ensinava lances isolados sem uma camada visual e conceitual das **ideias estratégicas** (esqueleto de peões, rupturas temáticas, mapa de peças, trocas boas vs. ruins, planos de meio-jogo, final típico e partida-modelo).
2. `get_section_learn_data` e `list_explore_openings` em `opening_courses.py` utilizavam `rating_band_for_elo(1550)` fixo, ignorando a diferença real entre os ritmos do usuário (ex.: Rapid `~1613` vs Blitz `~1103` em `data/lotus.db`).

## Decisão
1. **Catálogo modular de 12 arquétipos estruturais (`backend/app/data/pawn_structures_catalog.json`):**
   - Cada arquétipo (baseado em *Flores Rios*, *Watson* e *Fine*) contém uma *tabiya* (`tabiya_fen` validada via `python-chess`), resumo do esqueleto de peões, setas semânticas (`plan`, `best`, `opp`, `err`), setas de manobras de peças, casas-chave (`strong`, `weak`, `target`), mapa de peças, bússola de trocas e planos de meio-jogo separados por cor (`white`/`black`), perspectiva de final, armadilhas típicas e uma mini-partida modelo validada lance a lance.
   - O serviço `backend/app/services/opening_structures.py` mapeia todos os sistemas de `opening_systems.py` e todas as entradas de `opening_trails_catalog.json` para um arquétipo, aplicando notas específicas por abertura (`OPENING_FOCUS_NOTES`) e orientando automaticamente a leitura para a cor do usuário.
2. **Elo dinâmico por ritmo (`resolve_elo_for_time_classes`):**
   - `fetch_player_ratings` em `weakness_report.py` passa a ser pública (com alias `_fetch_player_ratings` para retrocompatibilidade).
   - `resolve_elo_for_time_classes(ratings, time_classes, default_elo=1500)` seleciona `ratings.blitz` quando o filtro é exclusivamente `["blitz"]`, `ratings.rapid` quando `"rapid"` está incluído, com fallback para `latest_rating` e `default_elo`.
   - `opening_courses.py` (`get_opening_detail`, `get_section_learn_data`, `list_explore_openings`) e `recommender.py` (`build_opening_recommendations`) passam a usar essa função em vez de valor fixo.
3. **Sub-aba *Ideias & Estrutura* no frontend:**
   - `ChessBoard.tsx` ganha suporte a setas azuis (`kind: "plan"`) e destaque semântico de casas (`squareHighlights`).
   - `OpeningIdeasPanel.tsx` apresenta 3 lentes visuais (*Estrutura & Rupturas*, *Mapa de Peças*, *Partida-Modelo*) ao lado do dossiê editorial.

## Consequências
- **Positivas:** escala pedagógica imediata para todas as 25+ aberturas/sistemas sem repetir texto genérico; estatísticas e frequências do Lichess Explorer passam a refletir o Elo real de cada ritmo.
- **Negativas / Trade-offs:** notas estratégicas partem de 12 arquétipos compartilhados (complementados por `opening_focus_note`), que serão aprofundados com capítulos e notas específicas lance a lance nas Sprints 17–19.

## Alternativas Consideradas
- *Escrever um dossiê totalmente duplicado do zero para cada uma das 25+ aberturas:* rejeitado por gerar duplicação desnecessária entre sistemas que deságuam na mesma estrutura de peões.
- *Manter Elo único `rapid` para todos os ritmos:* rejeitado porque distorce recomendações e frequências do Explorer quando o usuário alterna o filtro global para `Blitz` (~510 pontos de diferença na base real).