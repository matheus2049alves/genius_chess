# ADR-0017: Árvore Viva em Camadas, Motor Híbrido e Fim do Cadeado Sequencial

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
No modelo anterior (Sprints 13–15), apenas 2 das 25 aberturas do catálogo tinham seções curadas com explicações, enquanto 23 caíam em um fallback linear de 1 linha curta fatiada em 3 seções sem notas (`_build_starter_sections`). Além disso:
- O cadeado sequencial (`locked`) impedia estudar imediatamente variantes enfrentadas no clube (como *Bowdler `2.Bc4`* ou *Alapin `2.c3`*).
- As respostas prováveis do oponente exibidas pelo Lichess Explorer não eram clicáveis nem permitiam expandir novos ramos.
- Não havia notas contrastivas (*"se jogar X → responda A; se jogar Y → responda B"*).

## Decisão
1. **Catálogo v2 completo (`opening_trails_catalog.json`):**
   - Todas as 25 aberturas passam a ter `structure_slug` e 3 a 11 capítulos distintos em camadas (`trunk`, `main_variant`, `anti_system`) com `step_notes`, `critical_ply_offset` e `contrast_note` validados por `python-chess`.
   - Na **Siciliana** (pretas), incluídos explicitamente **Contra Bowdler `2.Bc4`**, **Contra McDonnell/Grand Prix `2.f4`** e **Contra Smith-Morra `2.d4 cxd4 3.c3`**.
   - Na **Contra Francesa** (brancas), substituído o recorte de 5 lances por 5 capítulos reais (`6.a3!`, `6.Be2 + Ca3–c2`, `5...Bd7`, `...f6`, `3...b6`).
2. **Motor híbrido (`opening_explainer.py` + `repertoire_tree_builder.py`):**
   - `explain_opening_step` gera notas determinísticas via `python-chess` (roque, rupturas centrais, profilaxia, fianchetto, cravadas, ganhos de tempo) quando não há nota autoral.
   - `expand_opening_branch` (`POST /api/openings/{id}/branches/expand`) cria de forma idempotente capítulos `layer='auto_expanded'` usando Lichess Explorer (no Elo real do ritmo) + Stockfish MultiPV (`choose_practical_move`).
3. **Fim do cadeado e acompanhamento por domínio:**
   - Migração SQLite aditiva em `database.py` desbloqueia todas as seções legadas (`status='unlocked'`) e introduz `mastery_state` (`unseen` → `studied` → `tested` → `mastered`).
   - `upgrade_all_repertoire_trails` roda no startup preservando testes, histórico SRS e conclusões legadas (ex.: transferindo o status `completed` de *Contra Francesa* para o novo capítulo tronco).
   - `OpeningTrailBar.tsx` remove o `LockIcon` e exibe badges de camada/domínio + recomendação `is_recommended_next`; `OpeningLearnPanel.tsx` exibe `contrast_note` e torna respostas prováveis clicáveis (`Ver variante →` / `+ Expandir`).

## Consequências
- **Positivas:** fim total do deserto de conteúdo em 23 aberturas; estudo imediato de qualquer variante sem bloqueio artificial; navegação entre ramos e expansão com 1 clique.
- **Negativas / Trade-offs:** `upgrade_all_repertoire_trails` executa uma checagem leve no startup (idempotente via `catalog_version`).

## Alternativas Consideradas
- *Manter `locked` apenas nas variantes avançadas:* rejeitado por decisão explícita do usuário em favor de consulta livre com badges de domínio.