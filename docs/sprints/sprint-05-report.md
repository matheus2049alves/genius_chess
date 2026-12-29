# Relatório de Entrega — Sprint 5 (`Genius Chess` Frontend MVP)

- **Data:** 2026-12-28
- **Projeto:** Genius Chess
- **URL local:** `http://localhost:8080` (API em `http://localhost:8000`)
- **Status:** Concluído e verificado (MVP completo de ponta a ponta)

---

## 1. O que foi entregue

### Documentação
- [01-sprint-05-frontend-plan.md](file:///home/matheus/dev/projetos/genius_chess/docs/plans/01-sprint-05-frontend-plan.md) — replanejamento da Sprint 5 baseado no mockup editorial do usuário.
- [ADR-0005](file:///home/matheus/dev/projetos/genius_chess/docs/adr/0005-frontend-design-system.md) — paleta editorial, tipografia fixa (`Newsreader` + `IBM Plex Sans` + `IBM Plex Mono`), 3 telas (`01 Fraquezas`, `02 Aberturas`, `03 Treino`) e `chessground` + `chess.js`.

### Complementos no Backend (`Fase 5.0`)
- `backend/app/services/weakness_report.py` e `backend/app/schemas/analytics.py`:
  - `eval_curve` (`move_number` 1..40, avaliação média na ótica do usuário e tamanho de amostra).
  - `steepest_drop_window` (janela deslizante de 6 lances destacando a maior queda).
  - `ratings` (`rapid`, `blitz`, `latest_time_class`, `latest_rating`) extraídos dos headers `[WhiteElo]` / `[BlackElo]` do PGN (100% offline).
  - `sample_moves_san` em `opening.by_eco`.

### Frontend MVP (`frontend/`)
- **Design system & tabuleiro:**
  - `src/styles/tokens.css`, `src/styles/chessground-theme.css` (cores exatas `#ECE0C6` / `#56755F`) e `src/styles/app.css`.
  - `src/components/ChessBoard.tsx` (`chessground` + setas terracota/verde, destaque dourado de dica, orientação automática e suporte a clique + arrasto).
  - `src/components/EvalCurveChart.tsx` (gráfico SVG editorial com destaque na janela de queda e tooltip interativo).
  - `src/api/types.ts`, `src/api/client.ts` e `src/utils/chessHelpers.ts`.
- **3 Telas (sem aba `04 Sistema de design` e sem seletor de fontes):**
  - **`01 Fraquezas`** (`DashboardScreen.tsx`): rating real (`Rapid: 1597`, `Blitz: 1103`), meta configurável (`localStorage`), faixa Sync + Stockfish com polling em tempo real, filtros reais (`Rapid`/`Blitz`/`Ambas`, cor, período), 3 colunas de fase com vereditos dinâmicos, curva de avaliação, perfil, tabela ordenável ECO (W/D/L) e erros repetidos com atalho para treino.
  - **`02 Aberturas`** (`OpeningsScreen.tsx`): abas Nível 1 / Nível 2 / Nível 3, paginação entre sugestões, setas no Nível 1, stepper de lances nos Níveis 2 e 3, guarda editorial do Nível 3 com barra de progresso até 10 jogos, salvar/remover em `repertoire_lines` e alternância entre *"Jogado de fato"* e *"Salvas"*.
  - **`03 Treino`** (`DrillsScreen.tsx`): tabuleiro interativo orientado pela cor do usuário, promoção de peão, dica dourada, revelação com seta verde, barra SM-2 real (`Errei / Difícil / Bom / Fácil`) com previsão de intervalo em dias, filtros por tipo, botão *"Gerar novos drills"* e fila do dia clicável.

---

## 2. Resultados de Verificação

### Backend (`pytest` + `ruff`)
- `backend/.venv/bin/pytest -q backend/tests`: **`24 passed, 1 warning in 0.97s`** (incluindo asserções para `eval_curve`, `ratings` e `sample_moves_san`).
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

### Frontend (`tsc -b && vite build`)
- Resultado: **`dist/` gerado em `653ms`** com `0` erros TypeScript ou Vite:
  - `dist/index.html` (`0.91 kB`)
  - `dist/assets/index-CxQuVycT.css` (`33.75 kB`)
  - `dist/assets/index-DRQFa9Kd.js` (`341.64 kB`)

### Smoke Test de Integração ao Vivo (`:8080` ↔ `:8000`)
- `GET http://127.0.0.1:8080/` → **`HTTP 200`**, `<title>Genius Chess</title>`.
- `GET http://127.0.0.1:8000/api/health` (com `Origin: http://localhost:8080`):
  - **`HTTP/1.1 200 OK`**, `access-control-allow-origin: http://localhost:8080`
  - `games_count: 638`, `stockfish_available: true`.
- `GET http://127.0.0.1:8000/api/analytics/weaknesses`:
  - `games: 20`
  - `ratings`: **`rapid: 1597`**, **`blitz: 1103`**
  - `eval_curve_len: 40`, `steepest_drop_window`: **lances `21`–`26` (`drop_cp: 443.3`)**
  - `sample_moves`: `1.c4 e6 2.Nf3 d5 3.cxd5 exd5`.
- `GET http://127.0.0.1:8000/api/reviews/stats`:
  - `total_items: 58`, `due_now: 58` (`opening_line: 7`, `tactic: 30`, `game_blunder: 8`, `endgame: 13`).

---

## 3. Como executar o Genius Chess localmente

Em dois terminais:

```bash
# Terminal 1 — Backend (FastAPI + Stockfish)
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

```bash
# Terminal 2 — Frontend (Vite em localhost:8080)
cd frontend
export PATH="$HOME/.nvm/versions/node/v26.15.0/bin:$PATH"
npm run dev
```

Depois abra **`http://localhost:8080`** no Microsoft Edge.
