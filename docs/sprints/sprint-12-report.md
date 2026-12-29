# Relatório de Entrega — Sprint 12 (Guardas de Amostra, Sistemas do Jogador & Deduplicação)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação
- [Plano de Evolução — Sprints 12 a 15](file:///home/matheus/dev/projetos/genius_chess/docs/plans/04-evolution-sprints-12-15-openings-redesign.md)
- [ADR-0014](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0014-opening-data-guards-player-systems-and-dedup.md)
- [docs/README.md](file:///home/matheus/dev/projetos/genius_chess/docs/README.md) atualizado.

### Backend
- **`backend/app/services/opening_systems.py` (novo):**
  - `SYSTEM_REGISTRY` com todos os sistemas canônicos (brancas e pretas) e linhas representativas 100% validadas via `python-chess`.
  - `classify_player_opening_system` agrupa cada partida pelo que **o jogador** escolhe jogar, absorvendo desvios do oponente (ex.: Bowdler/Alapin/Closed/Najdorf/Smith-Morra → `siciliana`; Philidor/Petroff após `1.e4 e5 2.Nf3` → `italiana`; `French Defense 2...Qg5 3.Nxg5` → `contra-francesa`).
  - `aggregate_player_systems` consolida score bruto, `shrunk_score_pct`, IC 95% de Wilson, expectativa Elo, erros precoces, eval médio de saída e `focus_priority_score`.
- **`backend/app/services/crushing_lines.py`:**
  - Novo helper `load_crushing_position_keys(db)` retornando pares `(side, fen_key)` tanto da posição de gatilho quanto da posição pós-blunder.
  - `list_crushing_lines` agora aceita filtro opcional `system_slug`.
- **`backend/app/services/recommender.py` & `backend/app/schemas/openings.py`:**
  - **Guarda de amostra (Nível 1):** `n >= 5` plena; `3 <= n <= 4` com `is_small_sample=True` e `sample_badge="amostra pequena · n=X"`; `n <= 2` descartada por padrão, exceto erro catastrófico (`max_cp_loss >= 300`), exibido com `is_catastrophic_single=True` e `sample_badge="erro grave único"`.
  - **Deduplicação Crushing vs Nível 1:** posições já cobertas em `crushing_lines` são excluídas de `level1_move_adjustments`.
  - **Guarda de amostra + shrinkage + sinal correto (Nível 2):** exige `games_count >= 3`, marca `3..4` com selo, usa `shrunk_score_pct` para elegibilidade e calcula `estimated_gain_pct = round(practical_win_pct - current_shrunk_score_pct, 1)`, descartando variantes com ganho `<= 0.0`.
  - **Correção adicional descoberta nos testes:** `prefix_counts` no Nível 2 agora faz fallback via `system_prefix_counts` para não perder recomendações quando o `opening_classifier` reclassifica o ECO por posição.
- **`backend/app/services/weakness_report.py` & `backend/app/schemas/analytics.py`:**
  - Campos opcionais retrocompatíveis `system_slug`, `system_name`, `is_small_sample`, `is_catastrophic_single` e `sample_badge` adicionados.

### Testes
- Novo [test_opening_data_fixes.py](file:///home/matheus/dev/projetos/genius_chess/backend/tests/test_opening_data_fixes.py) cobrindo: legalidade das linhas do registro de sistemas, agrupamento ignorando desvios do oponente, guarda de amostra + exceção catastrófica (`>= 300 cp`), shrinkage + sinal do Nível 2 (descartando variantes piores), e deduplicação contra `crushing_lines`.
- Atualizados `test_recommendations_use_explorer_applies_practical_override` (3 jogos para exercitar a guarda) e `test_positions_pv_migration_and_refutation_lookup` (`cp_loss=310` para exercitar a exceção catastrófica).

---

## 2. Resultados de Verificação

### Testes (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -v backend/tests`: **`56 passed, 1 warning in 7.16s`**.
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Smoke Test Real em `data/lotus.db`
- **Rapid (`173` partidas):**
  - `black | siciliana` — `n=49`, `45.9%` (`shrunk 46.2%`, `prio=34.58`)
  - `white | italiana` — `n=28`, `53.6%` (`shrunk 53.1%`, `prio=20.15`)
  - `white | inglesa` — `n=14`, `71.4%` (`shrunk 66.7%`)
  - `white | contra-francesa` — `n=7`, `42.9%` (`shrunk 45.5%`, `prio=34.67`)
- **Rapid + Blitz (`1.420` partidas):**
  - `black | siciliana` — `n=378`, `48.5%`
  - `white | italiana` — `n=209`, `51.2%`
  - `white | contra-francesa` — `n=59`, `54.2%`
  - `white | inglesa` — `n=49`, `65.3%`
- **Nível 1 (`10` itens):** zero ocorrências `n <= 2` comuns, zero duplicatas com `crushing_lines` (`dup=False` em todos), item `n=3` exibindo `sample_badge="amostra pequena · n=3"`.
- **Nível 2 (`10` itens):** zero ocorrências `n <= 2`, todos com `current_shrunk_score_pct` preenchido.
