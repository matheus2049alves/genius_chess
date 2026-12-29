# Relatório de Entrega — Sprint 3

- **Data:** 2026-12-28
- **Projeto:** Lotus Local Trainer
- **Conta analisada:** `Drunk_Magnus77` (20 partidas `rapid`, 675 lances do usuário)
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação
- [ADR-0003](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0003-weakness-metrics-and-player-profile.md) — Definição exata de métricas por fase (Abertura / Meio-jogo / Final), conversão White-POV → User-POV, inferência determinística de perfil e snapshots.

### Motor de Diagnóstico (`backend/app/services/weakness_report.py`)
- Métricas por fase considerando apenas `analysis_status = 'done'` e ritmos padrão `("rapid", "blitz")`:
  - **Abertura:** erros precoces (`cp_loss >= 120`), avaliação média na saída (`exit_eval_cp` clampado em `[-1000, +1000]`) e ranking por `(eco, user_color)`.
  - **Meio-jogo:** ACPL, blunders táticos (`cp_loss >= 200`), chances perdidas (`eval_before >= +200` com `cp_loss >= 150`) e ACPL com ambas as damas no tabuleiro.
  - **Final:** taxa de conversão (`>= +150 cp` → vitória) e taxa de defesa (`<= -150 cp` → empate/vitória).
- Inferência explicável de perfil (`infer_player_profile`): `system`, `solid`, `dynamic` ou `balanced`, com `confidence` (`low` / `medium` / `high`) e `reasons` numéricos.
- Persistência e consulta em `weakness_snapshots` (`save_weakness_snapshot`, `list_weakness_snapshots`).

### API & CLI
- `backend/app/schemas/analytics.py` e `backend/app/routers/analytics.py`:
  - `GET /api/analytics/weaknesses`
  - `POST /api/analytics/snapshots`
  - `GET /api/analytics/snapshots`
- `backend/app/main.py`: versão `0.3.0`, router de analytics registrado.
- `backend/app/cli.py`: novo subcomando `report` (`--period`, `--side`, `--time-classes`, `--save-snapshot`).

---

## 2. Resultados de Verificação Automatizada

### Testes (`pytest`)
Comando: `backend/.venv/bin/pytest -v backend/tests`
- Resultado: **`18 passed, 1 warning in 0.59s`**
  - `test_weakness_report.py` (3/3): exatidão das métricas por fase (incluindo conversão de perspectiva Brancas/Pretas e exclusão de `bullet`), classificação dos 3 perfis (`system`, `solid`, `dynamic` + amostra vazia) e endpoints `/api/analytics/weaknesses` e `/api/analytics/snapshots`.

### Lint (`ruff`)
Comando: `backend/.venv/bin/ruff check backend`
- Resultado: **`All checks passed!`**

---

## 3. Primeiro Diagnóstico Real — `Drunk_Magnus77` (20 partidas `rapid`)

Lote extra analisado com Stockfish 17.1: `15` novas partidas em **`59.20s`** (média **`3.95s`/partida**, `engine_calls=953`, `cache_hits=47`).

| Métrica | Valor Real | Leitura |
| :--- | :---: | :--- |
| **ACPL Global** | **`49.8 cp`** | 675 lances do usuário em 20 partidas |
| **Abertura — ACPL** | **`23.6 cp`** | Ponto forte |
| **Abertura — Eval médio na saída** | **`+95.0 cp`** | Sai consistentemente bem da abertura |
| **Abertura — Erros precoces (`>=120 cp`)** | **`7` (`0.35`/jogo \| `3.8%`)** | Baixa taxa de erros iniciais |
| **Meio-jogo — ACPL** | **`60.5 cp`** | Maior perda relativa (`56.5 cp` c/ damas) |
| **Meio-jogo — Blunders (`>=200 cp`)** | **`31` (`1.55`/jogo \| `8.4%`)** | Principal gargalo atual |
| **Meio-jogo — Chances perdidas** | **`30` (`1.50`/jogo)** | Alto potencial de ganho rápido |
| **Final — ACPL** | **`56.5 cp`** | 8 partidas chegaram ao final |
| **Final — Conversão (`>= +150 cp`)** | **`57.1%` (`4/7`)** | 3 vantagens desperdiçadas |
| **Final — Defesa (`<= -150 cp`)** | **`40.0%` (`2/5`)** | Amostra ainda pequena |

- **Perfil inferido:** **Sistema / Baixa complexidade** (`style=system`, `confiança=medium`) — disparado por `1.55` blunders/jogo no meio-jogo (limiar `>= 1.5`). Tags recomendadas: `system`, `solid`.
- **Snapshot salvo:** `5` linhas gravadas em `weakness_snapshots` (`opening`, `middlegame`, `endgame`, `A13`, `C50`).

### Top 5 Pontos Críticos
1. `game #625` vs `RyanC224` (`B00`, middlegame, ply 47): `a1c1` (melhor `a1d1`) — perda **`786 cp`**
2. `game #635` vs `UlemjtugsUlemj` (`C23`, middlegame, ply 52): `g8g7` (melhor `g8h8`) — perda **`741 cp`**
3. `game #637` vs `chessplayer_2035` (`C20`, middlegame, ply 74): `d2d1` (melhor `a5c3`) — perda **`680 cp`**
4. `game #628` vs `ViniciusVeneza` (`B21`, middlegame, ply 38): `f7g7` (melhor `f7f8`) — perda **`611 cp`**
5. `game #637` vs `chessplayer_2035` (`C20`, middlegame, ply 92): `f4c1` (melhor `a1b1`) — perda **`609 cp`**

---

## 4. Prontidão para a Sprint 4
- [x] Diagnóstico por fase e perfil inferido funcionando via CLI e API.
- [x] `weakness_snapshots` populado.
- [ ] **Próximo passo (Sprint 4):** criar `opening_catalog.json` (~40–60 linhas ECO), `opening_catalog.py`, recomendador em 3 níveis (`recommender.py`), motor de drills / SM-2 (`srs_service.py`), rotas `/api/openings/*`, `/api/repertoire`, `/api/reviews/*` e comando CLI `recommend`.
