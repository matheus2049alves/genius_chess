# Relatório de Entrega — Sprint 19 (Active Recall Puro, Desafio Misturado, SRS Crítico e Sparring de 12 Lances)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Active Recall Puro & Alternativas Equivalentes
- **`backend/app/services/opening_courses.py`:**
  - `test_options_san` agora retorna `[]` em todos os passos (múltipla escolha removida).
  - Adicionado `conceptual_hint` sem vazar o lance SAN exato da resposta (`_build_conceptual_hint`).
  - Nova função `check_section_move` (`POST /api/openings/{id}/sections/{section_id}/check-move`) que aceita lances equivalentes (`cp_loss <= 15` ou `win_pct_loss <= 1.5` e `cp_loss <= 25`) sem registrar erro em `missed_moves`.
- **`frontend/src/components/openings/OpeningTestPanel.tsx`:**
  - Bloco *"Ou escolha o lance"* removido por completo.
  - Dicas graduais em 2 estágios (*Dica conceitual* → *Destacar peça no tabuleiro*), descontando o acerto de primeira.
  - Integração com `check-move` exibindo feedback neutro construtivo quando o usuário joga uma alternativa sólida.

### Teste Intercalado de Bifurcações & SRS no Ponto Crítico
- **`backend/app/services/opening_courses.py` (`build_mixed_branch_test`):** novo endpoint `GET /api/openings/{id}/mixed-test?limit=6&seed=...` sorteando bifurcações sem revelar o nome do capítulo.
- **`frontend/src/components/openings/OpeningMixedTestPanel.tsx`:** fluxo interativo sem múltipla escolha, animando o gatilho do oponente, revelando a variante ao final e listando links diretos para revisar capítulos errados.
- **`backend/app/services/srs_service.py`:** `_resolve_review_item` (`trail_sec:<id>`) passa a respeitar `critical_ply_offset`, iniciando a revisão diretamente no ponto de decisão com `line_prefix_san`, `prev_fen` e `opponent_last_move_uci`.

### Sparring de Abertura (12 Lances)
- **`backend/app/services/opening_sparring.py`:**
  - `pick_sparring_opponent_move` (`POST /api/openings/{id}/sparring/opponent-move`): sorteia respostas humanas ponderadas via `LichessExplorerClient` no Elo real do ritmo, transitando para `engine.analyze_multipv(multipv=3)` ao sair do livro (com fallback local seguro).
  - `evaluate_sparring_session` (`POST /api/openings/{id}/sparring/evaluate`): retorna até qual *ply* seguiu o repertório, primeiro desvio (`user` / `opponent`), avaliação final em cp / Win% e `can_expand_opponent_deviation`.
- **`frontend/src/components/openings/OpeningSparringPanel.tsx`:** nova sub-aba **Sparring** em `OpeningsScreen.tsx`, permitindo iniciar do lance 1 ou do capítulo atual e salvar com 1 clique qualquer desvio do rival como novo capítulo do repertório.

### Governança
- Criado `docs/adr/0019-active-recall-interleaved-branches-and-sparring.md` e atualizado `docs/README.md`.

---

## 2. Resultados de Verificação

### Testes Backend (`pytest`)
- `backend/.venv/bin/pytest -q backend/tests`: **`71 passed, 1 warning in 13.48s`** (incluindo nova suíte `test_mixed_branch_test_and_sparring.py` e `test_opening_courses_and_trails.py` atualizada).

### Lint Backend (`ruff`)
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- `PATH="/home/matheus/.nvm/versions/node/v26.15.0/bin:$PATH" npm --prefix frontend run build`: **`✓ built in 887ms`**, **0 erros** (`dist/assets/index-Bx6BV0Rb.js` 445.55 kB, `dist/assets/index-6rDqb-Dn.css` 79.40 kB).
- *Nota não-bloqueante:* aviso do Rollup sobre `import("chess.js")` dinâmico em `OpeningMixedTestPanel.tsx` já estar importado estaticamente em outros módulos (funcionalidade e build 100% íntegros).

---

## 3. Ciclo Sprints 16–19 Concluído
1. **Sprint 16:** 12 arquétipos estruturais (`pawn_structures_catalog.json`), sub-aba **Ideias & Estrutura** com setas/casas semânticas e Elo dinâmico por ritmo (`rapid=1613` vs `blitz=1103`).
2. **Sprint 17:** Catálogo v2 (25 aberturas, **93 capítulos** em camadas incluindo Bowdler/Grand Prix/Smith-Morra na Siciliana e 5 capítulos na Contra Francesa), motor híbrido (`opening_explainer.py` + `repertoire_tree_builder.py`), contraste e **fim do cadeado `locked`**.
3. **Sprint 18:** Auditoria local em batch (`82.8 ms` em 1.420 partidas), `% de Cobertura`, **Maiores buracos reais** expansíveis em 1 clique e histórico pessoal por lance.
4. **Sprint 19:** **Active Recall puro** sem múltipla escolha + alternativas `<= 15 cp`, **Desafio misturado** de bifurcações, SRS a partir de `critical_ply_offset` e **Sparring de 12 lances**.
