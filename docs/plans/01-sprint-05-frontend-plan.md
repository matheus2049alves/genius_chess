# Plano da Sprint 5 — Frontend MVP (`Genius Chess`)

- **Data:** 2026-12-28
- **Marca:** `Genius Chess`
- **URL local:** `http://localhost:8080` (API em `http://localhost:8000`)
- **Direção visual:** Editorial ("clube de xadrez, não startup"), derivada do mockup aprovado pelo usuário.
- **Tipografia fixa:** `Newsreader` + `IBM Plex Sans` + `IBM Plex Mono` (sem seletor de fontes).
- **Navegação:** 3 telas — `01 Fraquezas`, `02 Aberturas`, `03 Treino` (aba `04 Sistema de design` removida).

## Fases

### Fase 5.0 — Documentação & Complementos no Backend
- Registrar `ADR-0005` com tokens de design, tipografia em 3 vozes, escolha do `chessground` e fluxo SRS.
- Estender `GET /api/analytics/weaknesses` com:
  - `eval_curve` (`move_number`, `avg_eval_cp`, `sample_size`) para os lances `1..40` na ótica do usuário.
  - `steepest_drop_window` (`start_move`, `end_move`, `drop_cp`) destacando a janela de maior queda.
  - `ratings` (`rapid`, `blitz`, `latest_time_class`, `latest_rating`) extraídos offline dos headers `[WhiteElo]`/`[BlackElo]` do PGN.
  - `sample_moves_san` em `opening.by_eco`.

### Fase 5.1 — Bootstrap Vite + Design System + `<ChessBoard />`
- Criar `frontend/` com Vite + React 19 + TypeScript + `chess.js` + `chessground`.
- Implementar `src/styles/tokens.css`, `src/styles/chessground-theme.css` e `src/styles/app.css`.
- Criar `src/api/types.ts`, `src/api/client.ts`, `src/utils/chessHelpers.ts` e `src/components/ChessBoard.tsx`.

### Fase 5.2 — Tela `01 · Fraquezas`
- Cabeçalho dinâmico com rating real e barra de progresso até meta configurável (`localStorage`, padrão `2000`).
- Faixa de sincronização e fila de análise em tempo real (`POST /api/sync`, `POST /api/analysis/enqueue`, polling `GET /api/analysis/status`).
- Filtros de ritmo (`Rapid`/`Blitz`/`Ambas`), cor (`Ambas`/`Brancas`/`Pretas`) e período (`Tudo`/`90d`/`30d`).
- 3 colunas de fases com vereditos dinâmicos em itálico e destaque terracota na fase crítica.
- Gráfico SVG interativo (`EvalCurveChart`) com tooltip no hover + bloco de perfil real.
- Tabela ordenável `Aberturas, por resultado` com barra W/D/L e `Erros que mais se repetem`.

### Fase 5.3 — Tela `02 · Aberturas`
- Abas horizontais `Nível 1 · Ajuste de lance`, `Nível 2 · Variante irmã`, `Nível 3 · Nova abertura`.
- Navegação entre múltiplas sugestões (`1 de N`), setas terracota/verde no Nível 1, stepper de lances nos Níveis 2 e 3 e aviso editorial de guarda (`>= 10` jogos) no Nível 3.
- Ação `"Salvar no repertório"` (`POST /api/repertoire`) e `"Virar exercício de treino"`.
- Seção `Seu repertório atual` com alternância entre *"O que você joga de fato"* e *"Linhas salvas para estudar"* (com remoção).

### Fase 5.4 — Tela `03 · Treino`
- Tabuleiro interativo `chessground` + `chess.js` orientado pela cor do usuário (clique e arrasto + promoção).
- Validação instantânea contra `best_uci`, dica dourada, revelação com seta verde e barra SM-2 real (`Errei / Difícil / Bom / Fácil`) com previsão de intervalo em dias.
- Fila do dia filtrável por categoria (`opening_line`, `tactic`, `game_blunder`, `endgame`) e geração de novos drills.

### Fase 5.5 — Verificação, Build & Relatório
- `pytest -v` e `ruff check` no backend.
- `npm run build` no frontend.
- Smoke test de integração real entre `:8080` e `:8000` (incluindo CORS) + relatório `docs/sprints/sprint-05-report.md`.
