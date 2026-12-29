# Relatório de Entrega — Sprint 6 (Precisão `Win%`, Refutação PV & UX Limpa)

- **Data:** 2026-12-28
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação
- [02-evolution-sprints-06-08-plan.md](file:///home/matheus/dev/projetos/genius_chess/docs/plans/02-evolution-sprints-06-08-plan.md) — plano completo de evolução (Sprints 6 a 8).
- [ADR-0007](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0007-win-probability-accuracy-and-refutation-pv.md) — curva `Win%`, `Accuracy %`, coluna `pv_uci`, extração retroativa de refutação, agrupamento ECO guarda-chuva e limpeza de UX.

### Backend
- **`backend/app/db/schema.sql` & `database.py`:** coluna `pv_uci TEXT` em `positions` com migração aditiva idempotente em `init_db`.
- **`backend/app/services/engine.py`:**
  - `PositionEval.pv_uci` (até 5 meios-lances salvos em novas análises Stockfish).
  - Helpers `cp_to_win_pct`, `compute_win_pct_loss` e `move_accuracy_pct` (modelo público Lichess).
- **`backend/app/services/analysis_worker.py`:**
  - Leitura e gravação de `pv_uci` em `positions`.
  - `_load_known_opening_fens` agora indexa todas as FENs intermediárias de `opening_catalog` e `repertoire_lines`.
- **`backend/app/services/weakness_report.py` & `schemas/analytics.py`:**
  - Precisão (%) global e por fase (`opening`, `middlegame`, `endgame`).
  - `move_buckets` (`1–10`, `11–20`, `21–30`, `31–40`, `41+`) sem viés de sobrevivência.
  - `trend_30d` (comparativo dos últimos 30 dias vs histórico geral).
  - `lookup_refutations_batch` resolvendo `refutation_san` em lote via cache `positions` (zero N+1).
  - `CriticalBlunder` enriquecido com `move_number`, `played_san`, `best_san`, `refutation_san` e `win_pct_loss`.
  - Separação de aberturas distintas em ECOs guarda-chuva (`A00`, `B00`, `B20`, `C00`, `C20`, `D00`) com `Counter.most_common(1)` para nome e linha de exemplo.
  - Mensagens de perfil reescritas em linguagem natural de treinador (sem limiares de debug).
- **`backend/app/services/recommender.py` & `schemas/openings.py`:**
  - Nível 1 com `move_number`, `line_prefix_san`, `refutation_san`, `avg_win_pct_loss`, `primary_game_id`, `primary_ply` e flag `is_tactical_punishment`.
  - Nível 3 com `level3_max_sample` e `level3_sample_ready`, diferenciando amostra insuficiente de aberturas saudáveis.

### Frontend
- **`src/App.tsx`:** remoção da faixa `localhost:8080` e textos técnicos; ritmo global **`Rapid` | `Blitz` | `Ambos`** (padrão `Rapid`) e widget compacto de **Sincronizar / Stockfish** na sidebar.
- **`src/components/MovePhaseAccuracyChart.tsx`:** novo gráfico por faixa de lances (`1–10`..`41+`) com destaque terracota na faixa crítica.
- **`src/screens/DashboardScreen.tsx`:** banner **Foco de hoje**, filtros `Cor`/`Período` no topo, badge de evolução 30d, precisão (%) nas 3 fases, tabela ECO com contagens absolutas (`V · E · D`) e erros com número real do lance e refutação.
- **`src/screens/OpeningsScreen.tsx`:** herda ritmo global, lista selecionável de sugestões (fim do paginador cego), linha completa e refutação no Nível 1, correção da barra do Nível 3 quando saudável, notação `SAN` nas linhas salvas e preview clicável no tabuleiro.

---

## 2. Resultados de Verificação

### Testes (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -v backend/tests`: **`31 passed, 1 warning in 2.26s`** (incluindo os 4 novos testes em `test_win_pct_and_refutation.py`).
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`** (após auto-fix de 3 avisos menores de import/tipagem/f-string).

### Build Frontend (`tsc -b && vite build`)
- Resultado: **`dist/` gerado em `2.13s` com 0 erros** (`index-BW10rZLO.js` 345.30 kB, `index-DigSpUCM.css` 41.70 kB).

### Smoke Test Real em `data/lotus.db`
- **Rapid (`170` partidas):** precisão global **`87,6%`** (`Abertura: 91,5%`, `Meio-jogo: 84,7%`, `Final: 90,1%`).
- **Faixas de lance (Rapid):**
  - `1–10`: `2,4%` erros graves (`91,3%` precisão)
  - `11–20`: `8,4%` erros graves (`84,3%` precisão)
  - **`21–30`**: **`9,7%`** erros graves (`84,3%` precisão — faixa crítica)
  - `31–40`: `6,5%` erros graves (`87,4%` precisão)
  - `41+`: `5,2%` erros graves (`91,1%` precisão)
- **Top blunder (Rapid):** lance `29` `Kg2` (melhor `Qxb4`), **permite `Qxe4+`**, **`−83,7% Win`**.
- **Separação ECO `A00`:** `Van t Kruijs Opening`, `Kings Fianchetto Opening`, `Polish Opening Czech Defense`, `Grob Opening`, `Saragossa Opening` corretamente separados.
- **Nível 3 (`level3_sample_ready: True`, `max_sample: 17`):** aviso saudável exibido sem barra enganosa.

---

## 3. Prontidão para a Sprint 7
- [x] `positions.pv_uci` migrado em `data/lotus.db`.
- [ ] Registrar `ADR-0008` e implementar **Gaveta Lateral de Revisão de Partidas (`GameReviewDrawer`)** + extração offline de relógio `%clk` e `time_management`.
