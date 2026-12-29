# Relatório de Entrega — Sprint 9 (Classificação por Posição, Rigor Estatístico, Agrupamento por FEN & Lichess Explorer)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Documentação e Configuração
- [Plano de Evolução — Sprints 9 a 11](file:///home/matheus/dev/projetos/genius_chess/docs/plans/03-evolution-sprints-09-11-plan.md)
- [ADR-0011](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0011-position-opening-classification-statistics-and-lichess-explorer.md)
- `.env.example` e `backend/app/config.py` atualizados com `LICHESS_API_TOKEN`, `LICHESS_EXPLORER_ENABLED`, `LICHESS_EXPLORER_CACHE_TTL_DAYS` e `LICHESS_EXPLORER_BASE_URL`.

### Banco de Dados (Migração Aditiva)
- `backend/app/db/schema.sql`: criadas tabelas idempotentes `explorer_cache` (com índice por `fetched_at`) e `game_opening_deviations` (FK para `games(id) ON DELETE CASCADE`).

### Backend
- **`backend/app/data/opening_book_positions.json` (165 linhas curadas e 100% validadas via `python-chess`) & `backend/app/services/opening_classifier.py`:**
  - Índice em memória por `fen_key` normalizada (inclui `opening_book_positions.json`, `opening_catalog.json` e suporte a arquivos `.tsv` Lichess em `backend/app/data/eco/`).
  - `classify_game_opening_by_fens` atribui a abertura mais específica alcançada até o ply 16 (resolvendo transposições) com fallback seguro para ECO/nome do PGN.
  - `get_static_opening_book_fens()` integrado em `analysis_worker.py` (`_load_known_opening_fens`), enriquecendo automaticamente o reconhecimento do badge `book`.
- **`backend/app/services/weakness_report.py` & `backend/app/schemas/analytics.py`:**
  - Helpers estatísticos: `wilson_score_interval`, `bayesian_shrunk_score`, `elo_expected_score` e `compute_recency_weight`.
  - `OpeningEcoStat` enriquecido com `family`, `score_ci_low`, `score_ci_high`, `shrunk_score_pct`, `expected_score_pct`, `elo_score_delta`, `focus_priority_score` e `classified_by_position`.
  - Novo bloco `opening_focus` (top 3 aberturas prioritárias por frequência, déficit contra expectativa Elo e erros precoces, com desconto para amostras pequenas).
  - Novo bloco `repeated_opening_mistakes` agrupando **todos os erros de abertura do usuário por `(user_color, fen_key)`** (mesmo lances errados distintos na mesma posição), ranqueados por `impact_score = occurrences × avg_win_pct_loss × avg_recency_weight`, com `line_prefix_san` e `refutation_san`.
- **`backend/app/services/lichess_explorer.py`, `backend/app/services/theory_deviation.py`, `main.py`, `routers/games.py` & `schemas/games.py`:**
  - `LichessExplorerClient` com cache SQLite (TTL 30 dias), *rate limiting* conservador, header `Authorization: Bearer <token>`, retry em `429` e fallback offline limpo em `401`/`403`/erro de rede.
  - `compute_game_theory_deviation` identificando 1º desvio do usuário e do oponente, distinguindo **novidade** de **erro teórico** (`ΔWin% >= 8.0` ou `cp_loss >= 70`) e retornando `top_book_moves`.
  - `GET /api/games/{game_id}` retorna `theory_deviation` sem nenhuma chamada externa (`allow_remote=False`).
  - Novo endpoint `POST /api/games/{game_id}/theory-deviation` dispara verificação sob demanda via Lichess Explorer e persiste em `game_opening_deviations`.
  - `HealthResponse` enriquecido com `lichess_explorer_configured` e `explorer_cache_count`.

### Frontend
- **`src/api/types.ts` & `src/api/client.ts`:** novos tipos e método `api.computeGameTheoryDeviation`.
- **`src/screens/DashboardScreen.tsx`:** cards de **Foco de abertura**, coluna ordenável **Δ Elo** e subtexto `IC 95%` na tabela de aberturas, e seção de erros usando `repeated_opening_mistakes` agrupados por FEN.
- **`src/screens/GamesScreen.tsx`:** faixa compacta **Livro / Teoria** com salto direto ao lance de desvio, selo *Novidade* / *Erro teórico*, alternativas teóricas e botão **Checar no Lichess**.
- **`src/styles/app.css`:** estilos editoriais adicionados para os novos blocos sem quebrar layout responsivo.

---

## 2. Resultados de Verificação

### Testes (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -v backend/tests`: **`45 passed, 1 warning in 4.37s`** (incluindo os novos `test_opening_classifier_and_stats.py` e `test_lichess_explorer_and_deviation.py` com `httpx.MockTransport`).
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Build Frontend (`tsc -b && vite build`)
- Resultado: **`dist/` gerado com 0 erros** (`index-Dtznjw14.js` 385.11 kB, `index-DhkSbd0g.css` 51.14 kB).

### Smoke Test Real em `data/lotus.db`
- **Migração idempotente (`init_db`):** tabelas `explorer_cache` e `game_opening_deviations` criadas sem afetar os dados existentes.
- **`rapid` (170 jogos):** **`0.58s`**, `opening_focus` identificando:
  - `B50` (black) Sicilian Defense (`n=42`, score `46.4%`, esperado `49.9%`, `Δ -3.5 pp`, IC 95% `[32.3, 61.2]`)
  - `C00` (white) French Defense (`n=6`, score `50.0%`, esperado `67.4%`, `Δ -17.4 pp`, IC 95% `[18.8, 81.2]`)
  - `B21` (black) Sicilian Defense McDonnell Attack (`n=5`, score `20.0%`, esperado `48.6%`, `Δ -28.6 pp`, IC 95% `[3.6, 62.4]`)
- **`rapid+blitz` (1.417 jogos):** `3.96s`, `54/169` buckets classificados por posição. *Nota de perfil:* o custo de `3.96s` concentra-se quase integralmente no parse duplo pré-existente de PGN (`extract_pgn_clocks_and_meta` + `_extract_sample_moves_san`); a classificação por posição e o agrupamento por FEN adicionam custo desprezível.
- **`compute_game_theory_deviation` (offline) na partida `#2693`:** `src=local`, desvio do usuário no ply 4 (`2...d5`, novidade `err=False`), desvio do oponente no ply 5 (`Nd2`).
