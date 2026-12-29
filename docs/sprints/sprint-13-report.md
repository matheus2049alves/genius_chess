# Relatório de Entrega — Sprint 13 (Trilhas, Progresso, Testes, Endpoints & Integração SRS)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação & Banco de Dados
- [ADR-0015](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0015-opening-courses-trails-tests-and-srs-integration.md) e [docs/README.md](file:///home/matheus/dev/projetos/genius_chess/docs/README.md) atualizados.
- `backend/app/db/schema.sql`: adicionadas 3 tabelas idempotentes:
  - `repertoire_openings` (`UNIQUE(side, slug)`)
  - `opening_trail_sections` (`UNIQUE(opening_id, order_index)`)
  - `opening_section_tests` (histórico de testes, `missed_moves_json`, `needs_relearn`, `repeated_missed_json`, `srs_review_item_id`)
  - Índices `idx_opening_trail_sections_opening` e `idx_opening_section_tests_section`.

### Catálogo Curado de Trilhas
- **`backend/app/data/opening_trails_catalog.json`:** `25` aberturas **100% validadas via `python-chess`** (incluindo correção de `c7c5` → `c6c5` em `contra-caro-kann`).
  - Trilhas completas de **8 seções** para `siciliana` (pretas) e `italiana` (brancas).
  - Trilhas iniciais de **3 seções** (*Fundamentos*, *Linha principal*, *Consolidação*) para os demais sistemas.

### Serviços & Endpoints
- **`backend/app/services/opening_courses.py` (novo):**
  - `sync_auto_repertoire_openings`, `build_openings_hub` (foco único por frequência × prejuízo + cards por cor), `get_opening_detail` (trilha + golpes filtrados por `system_slug` + `my_errors` agrupados por FEN com guarda de amostra e dedup de golpes).
  - `get_section_learn_data`: passos lance a lance com explicação, `likely_replies` via Lichess Explorer e 3 opções legais (`test_options_san`).
  - `submit_section_test_result`: aprovação em **80% de primeira**, destravamento automático da próxima seção, agendamento SRS (**3 dias** aprovado / **amanhã** reprovado) e **regra pedagógica `needs_relearn=True`** ao errar o mesmo lance 2 vezes seguidas.
  - `list_explore_openings`, `add_opening_to_repertoire` e `archive_repertoire_opening`.
- **Novos endpoints em `backend/app/routers/openings.py` & `backend/app/schemas/openings.py`:**
  - `GET /api/openings/hub`
  - `GET /api/openings/explore`
  - `POST /api/openings/repertoire-openings` e `DELETE /api/openings/repertoire-openings/{opening_id}`
  - `GET /api/openings/{opening_id:int}`
  - `GET /api/openings/{opening_id:int}/sections/{section_id:int}`
  - `POST /api/openings/{opening_id:int}/sections/{section_id:int}/test-result`
- **Integração SRS (`backend/app/services/srs_service.py`, `schemas/reviews.py`, `routers/reviews.py`):**
  - Suporte completo a `ref_id = "trail_sec:<section_id>"`.
  - Novo campo `opening_trail_reviews` (*"Vindo das aberturas"*) em `GET /api/reviews/daily-session`.
  - `trail_section_id` aceito em `POST /api/reviews/focus`.
  - `credit_reviews_from_game` concede crédito SM-2 automático (`quality=4`) ao acertar posição da seção em nova partida real.

### Testes
- Novo [test_opening_courses_and_trails.py](file:///home/matheus/dev/projetos/genius_chess/backend/tests/test_opening_courses_and_trails.py) validando: legalidade de todas as linhas/seções, hub, detalhe, erro grave único (`>= 300 cp`), Aprender + Explorer mockado, reprovação + `needs_relearn` na 2ª falha no mesmo lance, aprovação + desbloqueio + SRS em 3 dias, bloco *Vindo das aberturas*, foco por `trail_section_id`, crédito em partida real e Explorar + adicionar/arquivar.

---

## 2. Resultados de Verificação

### Testes (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -v backend/tests`: **`58 passed, 1 warning in 9.37s`**.
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Smoke Test Real em `data/lotus.db`
- **`build_openings_hub(rapid)`:** **`0.27s`**, `12` aberturas detectadas, foco único selecionado (`Contra Francesa`, `n=7`, `42.9%`, `22.1 pp abaixo do esperado pelo Elo`).
  - *Nota:* em `rapid`, `Contra Francesa (prio=34.67)` superou `Siciliana (n=49, 45.9%, prio=34.58)` por 0,09 devido ao peso de `early_mistakes_per_game`; os dois aparecem lado a lado no topo do repertório.
- **`get_opening_detail(Siciliana, rapid+blitz)`:** **`1.09s`**, `trail=8`, `golpes=4`, `my_errors=10` (zero ruído `n <= 2`, zero duplicatas com golpes).
- **`get_opening_detail(Italiana, rapid+blitz)`:** `trail=8`, `golpes=4`, `my_errors=10`.
- **`list_explore_openings(q="caro")`:** `Caro-Kann` (`black`, `in_rep=False`) e `Contra Caro-Kann` (`white`, `in_rep=True`).
