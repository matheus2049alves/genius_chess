# Relatório de Entrega — Sprint 16 (Camada Conceitual "Ideias & Estrutura" + Arquétipos de Peões + Elo Dinâmico)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Governança
- **`docs/plans/05-evolution-sprints-16-19-openings-mastery.md`:** registro do plano aprovado das Sprints 16–19.
- **`docs/adr/0016-pawn-structure-archetypes-and-dynamic-elo.md`:** decisão arquitetural dos 12 arquétipos estruturais e Elo dinâmico por ritmo.
- **`docs/README.md`:** índice atualizado com plano, ADR-0016 e relatório da Sprint 16.

### Elo Dinâmico por Ritmo (Backend)
- **`backend/app/services/weakness_report.py`:** `fetch_player_ratings(db)` tornada pública (com alias `_fetch_player_ratings`) e novo helper `resolve_elo_for_time_classes(ratings, time_classes, default_elo=1500)`.
- **`backend/app/services/recommender.py`:** `build_opening_recommendations` passa a usar `resolve_elo_for_time_classes`.
- **`backend/app/services/opening_courses.py`:** removido o `rating_band_for_elo(1550)` hardcoded em `get_section_learn_data` e `list_explore_openings`; `get_opening_detail` passa a retornar `user_elo`, `rating_band` e `strategic_dossier`.

### Catálogo de Arquétipos & Dossiê Estratégico (Backend)
- **`backend/app/data/pawn_structures_catalog.json`:** **12 arquétipos estruturais canônicos** validados integralmente via `python-chess` (`tabiya_fen`, `semantic_arrows`, `piece_arrows`, `key_squares`, `piece_placement_map`, bússola de trocas e planos por cor, perspectiva de final, armadilhas típicas e `mini_model_game` com 14–26 *plies* legais e `checkpoints`).
- **`backend/app/services/opening_structures.py`:** mapeamento completo de todas as 25 entradas de `opening_trails_catalog.json` e todas as 33 entradas de `SYSTEM_REGISTRY` (`opening_systems.py`), com notas específicas (`OPENING_FOCUS_NOTES`) para as principais aberturas do repertório e fallback por ECO.
- **`backend/app/schemas/openings.py`:** schemas Pydantic `SemanticArrowResponse`, `KeySquareResponse`, `ModelGameStepResponse`, `MiniModelGameResponse`, `OpeningStrategicDossierResponse` e novos campos em `OpeningDetailResponse`.

### Interface "Ideias & Estrutura" & Setas Semânticas (Frontend)
- **`frontend/src/components/ChessBoard.tsx`:** suporte a setas `kind: "plan"` (brush azul) e destaque semântico de casas (`squareHighlights`).
- **`frontend/src/components/openings/OpeningIdeasPanel.tsx`:** nova visão com 3 lentes visuais (*Estrutura & Rupturas*, *Mapa de Peças* e *Partida-Modelo* interativa com atalhos de teclado e destaque de momentos-chave) ao lado do dossiê estratégico (esqueleto de peões, bússola de trocas, planos pós-teoria, final típico e armadilhas).
- **`frontend/src/screens/OpeningsScreen.tsx`:** nova primeira sub-aba **Ideias & Estrutura**, abertura automática nessa aba quando `completed_sections === 0` (sem `preferredSectionId`), e exibição da faixa de rating dinâmica do ritmo no cabeçalho (`Faixa Lichess 1400–1600–1800` / `1000–1200–1400`).
- **`frontend/src/api/types.ts` & `frontend/src/styles/app.css`:** tipagens e estilos editoriais fiéis a `tokens.css` (incluindo responsividade em `max-width: 1020px`).

---

## 2. Resultados de Verificação

### Testes Backend (`pytest`)
- `backend/.venv/bin/pytest -q backend/tests`: **`62 passed, 1 warning in 7.74s`** (incluindo nova suíte `test_opening_structures_and_dynamic_elo.py` — reexecutada após ajuste de lint: `4 passed in 0.60s`).

### Lint Backend (`ruff`)
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- `PATH="/home/matheus/.nvm/versions/node/v26.15.0/bin:$PATH" npm --prefix frontend run build`: **`✓ built in 690ms`**, **0 erros** (`dist/assets/index-BBajF6fS.js` 423.97 kB, `dist/assets/index-B5Q83Q4J.css` 73.78 kB).

### Smoke Test no Banco Real (`data/lotus.db`, read-only)
- `Ratings`: `rapid=1613`, `blitz=1103`.
- `Italiana (white)`: `struct=italian_pianissimo_c3_d3`, `rapid_band=1400,1600,1800`, `blitz_band=1000,1200,1400`, `model_plies=21`.
- `Contra Francesa (white)`: `struct=french_chain_d4_e5`, `rapid_band=1400,1600,1800`, `blitz_band=1000,1200,1400`, `model_plies=17`.
- `Siciliana (black)`: `struct=sicilian_open_d6_e5`, `rapid_band=1400,1600,1800`, `blitz_band=1000,1200,1400`, `model_plies=26`.

---

## 3. Prontidão para a Sprint 17
- Base estrutural (`pawn_structures_catalog.json` + `opening_structures.py`) e Elo dinâmico por ritmo prontos para alimentar a **Árvore Viva em 3 camadas**, o motor híbrido (`repertoire_tree_builder.py` + `opening_explainer.py`) e a remoção do cadeado sequencial (`locked`) na Sprint 17.
