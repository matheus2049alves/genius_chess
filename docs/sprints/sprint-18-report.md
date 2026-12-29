# Relatório de Entrega — Sprint 18 (Auditoria Contínua de Cobertura Real & Estatísticas Pessoais por Nó)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Auditoria Local de Cobertura Real (`repertoire_coverage.py`)
- **`backend/app/services/repertoire_coverage.py`:**
  - Constrói o grafo FEN completo (`user_expected`, `opp_covered`, `expected_section`) de todos os capítulos de cada abertura.
  - Matching `O(1)` via `_fast_fen_key` auditando `ply <= 16` (até o lance 8) em milissegundos.
  - **`compute_opening_coverage`:** calcula `total_games`, `covered_games`, `coverage_pct`, **Opponent Gaps** (desvios do oponente fora da árvore, priorizados por impacto) e **User Leaks** (desvios do usuário em relação à própria preparação, ligados a `target_section_id`).
  - **`compute_hub_coverage_summaries`:** versão batch de leitura única para os cards do hub de aberturas.
  - **`compute_section_step_personal_stats`:** histórico real do usuário em cada posição de uma seção (`games_seen`, `win_pct`, lance mais jogado e frequência).

### Integração na API
- **`backend/app/services/opening_courses.py`, `backend/app/schemas/openings.py`, `backend/app/routers/openings.py`:**
  - Novo endpoint `GET /api/openings/{opening_id}/coverage?period=...&time_classes=...`.
  - Resumo `coverage_pct` e `covered_games` adicionados a `RepertoireOpeningCardResponse`.
  - `coverage` adicionado a `OpeningDetailResponse` e `personal_stats` adicionado a `SectionStepResponse`.
  - Removida definição duplicada de `get_opening_coverage` apontada pelo `ruff` (`F811`).

### Interface
- **`frontend/src/components/openings/OpeningCoverageBanner.tsx`:** painel compacto acima da trilha exibindo `% de cobertura real`, top 3 **buracos reais (rivais fora da árvore)** com botão **`+ Cobrir no repertório`** (acionando `POST /branches/expand`) e top 2 **desvios seus da preparação** com link **`Ver capítulo →`**.
- **`frontend/src/components/openings/RepertoireCardsGrid.tsx`:** 3ª métrica **Cobertura** nos cards do repertório.
- **`frontend/src/components/openings/OpeningLearnPanel.tsx`:** selo `.personal-stats-pill` com frequência, score e lance mais jogado pelo usuário naquela posição.
- **`frontend/src/screens/OpeningsScreen.tsx`, `client.ts`, `types.ts`, `app.css`:** integração e estilos editoriais responsivos.

### Governança
- Criado `docs/adr/0018-repertoire-coverage-gap-audit.md` e atualizado `docs/README.md`.

---

## 2. Resultados de Verificação

### Testes Backend (`pytest`)
- Suíte completa antes do ajuste final de asserção: `67 passed, 1 failed` (`test_coverage_detects_opponent_gap_and_expands_increasing_coverage` esperava `covered_games == 6`, mas as partidas mockadas jogavam `2...Nc6` enquanto `FakeEngine` escolheu outra resposta contra `2.c4`, transformando o gap em leak corretamente).
- Após ajustar a asserção para verificar que `c2c4` sai de `top_opponent_gaps` e que uma partida seguindo o novo ramo aumenta `covered_games` para `4`:
  - `backend/.venv/bin/pytest -q backend/tests/test_repertoire_coverage_and_gaps.py`: **`2 passed, 1 warning in 0.91s`**.

### Lint Backend (`ruff`)
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- `PATH="/home/matheus/.nvm/versions/node/v26.15.0/bin:$PATH" npm --prefix frontend run build`: **`✓ built in 885ms`**, **0 erros** (`dist/assets/index-pEEz7L1j.js` 429.98 kB, `dist/assets/index-C9E0WTCM.css` 78.01 kB).

### Benchmark & Smoke Test no Banco Real (`data/lotus.db`, 1.420 partidas)
- **`compute_hub_coverage_summaries` (12 aberturas, 1.420 partidas):** **`82.8 ms`**
- **Italiana:** `3/209` (**1,4%**) em `36.7 ms` — top gaps: `3…h6` (**30×**), `3…d6` (**16×**, score **34,4%**), `4…h6` (7×).
- **Contra Francesa:** `0/59` (**0,0%**) em `31.9 ms` — top gaps: `2…b6` (4×), `2…d6` (3×), `2…Qh4` (2×).
- **Siciliana:** `4/378` (**1,1%**) em `46.9 ms` — top gaps: `3.Bc4` (**37×**), `2.d3` (**16×**, score **37,5%**), `3.Qxd4` (**10×**, score **35,0%**).

---

## 3. Prontidão para a Sprint 19
- Infraestrutura pronta para a última sprint do ciclo: **Active Recall puro** (remoção dos 3 botões de múltipla escolha + dicas em 2 níveis + `check-move` tolerando alternativas `<= 15 cp`), **Teste Intercalado de Bifurcações**, **SRS iniciando em `critical_ply_offset`** e **Sparring de Abertura (12 lances)**.
