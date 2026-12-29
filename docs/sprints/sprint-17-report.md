# Relatório de Entrega — Sprint 17 (Árvore Viva em Camadas, Motor Híbrido, Aprendizado Contrastivo e Fim do Cadeado)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Migração Aditiva e Fim do Cadeado (`schema.sql`, `database.py`)
- Novas colunas em `repertoire_openings`: `structure_slug`, `catalog_version`, `coverage_pct`, `covered_games`, `audited_games`.
- Novas colunas em `opening_trail_sections`: `layer`, `branch_fen_key`, `branch_trigger_uci`, `contrast_note_json`, `mastery_state`, `critical_ply_offset`, `chapter_source`.
- Default de `status` alterado para `'unlocked'`, com desbloqueio automático de seções legadas e backfill de `mastery_state = 'tested'` para seções concluídas.

### Explicador de 2ª Geração & Motor Híbrido
- **`backend/app/services/opening_explainer.py`:** explicação posicional determinística 100% local via `python-chess` (roque, trocas centrais, rupturas de peão, profilaxia, fianchetto, cravadas, ganhos de tempo e desenvolvimento), eliminando frases genéricas repetidas.
- **`backend/app/services/repertoire_tree_builder.py`:**
  - `build_hybrid_starter_sections`: construção automática de tronco + ramos alternativos via Lichess Explorer / `choose_practical_move` / `explain_opening_step` para aberturas fora do catálogo curado.
  - `expand_opening_branch`: criação idempotente sob demanda de capítulos `layer='auto_expanded'` para qualquer resposta frequente do oponente ainda não coberta.

### Catálogo v2 Expandido (`opening_trails_catalog.json`)
- **Todas as 25 aberturas** atualizadas com `structure_slug`, **93 capítulos distintos em camadas** (`trunk`, `main_variant`, `anti_system`), `step_notes`, `critical_ply_offset` e `contrast_note`, 100% validados por `python-chess`.
- Destaques reais de `data/lotus.db`:
  - **Siciliana (`black`):** **11 capítulos** incluindo **Contra Bowdler `2.Bc4`**, **Contra McDonnell/Grand Prix `2.f4`** e **Contra Smith-Morra `2.d4 cxd4 3.c3`**.
  - **Contra Francesa (`white`):** **5 capítulos reais** (`6.a3!` contra `...Qb6`, `6.Be2 + Ca3–c2`, `5...Bd7`, ruptura `...f6`, e desvio `3...b6`/`...Ba6`).

### Backend API & Migração Segura (`opening_courses.py`, `main.py`, `schemas/openings.py`, `routers/openings.py`)
- `upgrade_all_repertoire_trails` executada no `lifespan` preservando testes, histórico SRS e conclusões legadas.
- Removido bloqueio `status == 'locked'` em `submit_section_test_result`; adicionado `mastery_state` (`unseen` → `studied` → `tested` → `mastered`) e `is_recommended_next` (exatamente 1 capítulo por abertura).
- `get_section_learn_data` retorna `contrast_note`, notas automáticas via `opening_explainer.py` e links `target_section_id` / `target_section_title` em `likely_replies`.
- Novos endpoints:
  - `POST /api/openings/{opening_id}/sections/{section_id}/studied`
  - `POST /api/openings/{opening_id}/branches/expand`

### Frontend Sem Cadeado, Camadas, Contraste e Respostas Clicáveis
- **`frontend/src/components/openings/OpeningTrailBar.tsx`:** `LockIcon` removido; badges de camada (`Tronco`, `Variante principal`, `Anti-sistema`, `Expandido`), domínio (`Novo`, `Estudado`, `Aprovado`, `Dominado`) e selo `Recomendado agora`.
- **`frontend/src/components/openings/OpeningLearnPanel.tsx`:** marcação automática como estudada ao alcançar o último passo, card **Regra de decisão (contraste)** e botões clicáveis nas respostas prováveis (`Ver variante →` e `+ Expandir`).
- **`frontend/src/screens/OpeningsScreen.tsx`, `client.ts`, `types.ts`, `app.css`:** integração completa e estilos editoriais responsivos.

### Governança
- Criado `docs/adr/0017-hybrid-branching-repertoire-and-unlocked-mastery.md` e atualizado `docs/README.md`.

---

## 2. Resultados de Verificação

### Testes Backend (`pytest`)
- `backend/.venv/bin/pytest -q backend/tests`: **`66 passed, 1 warning in 13.10s`** (incluindo nova suíte `test_hybrid_repertoire_tree_and_explainer.py` e `test_opening_courses_and_trails.py` atualizada).

### Lint Backend (`ruff`)
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- `PATH="/home/matheus/.nvm/versions/node/v26.15.0/bin:$PATH" npm --prefix frontend run build`: **`✓ built in 899ms`**, **0 erros** (`dist/assets/index-DtYLMoEE.js` 426.49 kB, `dist/assets/index-DSZ9M1g5.css` 76.25 kB).

### Smoke Test de Migração (cópia de `data/lotus.db`)
- `Remaining locked sections: 0`
- **Siciliana:** 11 capítulos (`total_notes=52`), incluindo Bowdler `2.Bc4`, Grand Prix `2.f4` e Smith-Morra `3.c3`.
- **Contra Francesa:** 5 capítulos (`completed=3` preservados, `total_notes=14`).
- **Contra Escandinava:** 4 capítulos (`total_notes=8`) | **Contra Caro-Kann:** 4 (`total_notes=9`) | **Contra Siciliana:** 4 (`total_notes=7`).
- Nota: `Upgraded openings: 0` porque o banco local já havia sido migrado automaticamente no reload do servidor.

---

## 3. Prontidão para a Sprint 18
- Toda a árvore em camadas (`branch_fen_key`, `branch_trigger_uci`, `moves_uci_json`) está padronizada e pronta para a **Auditoria de Cobertura Real (`repertoire_coverage.py`)** sobre as 1.420 partidas na Sprint 18.
