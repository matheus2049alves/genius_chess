# Relatório de Entrega — Sprint 14 (Nova Aba 03 Aberturas — Home, Trilha, Aprender, Golpes & Meus Erros)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Infraestrutura Frontend
- **`frontend/src/components/ChessBoard.tsx`:**
  - `BoardArrow.kind` estendido com `"opp"` (seta dourada para lance do oponente).
  - Nova prop opcional `coordinates?: boolean` para mini-tabuleiros limpos nos cards do repertório.
- **`frontend/src/api/types.ts` & `frontend/src/api/client.ts`:**
  - Tipos completos para hub, detalhe da abertura, trilha, seção/passos, submissão de teste, explorar e *Vindo das aberturas* no Treino.
  - Novos métodos: `getOpeningsHub`, `getOpeningDetail`, `getOpeningSection`, `submitOpeningSectionTest`, `exploreOpenings`, `addRepertoireOpening` e `removeRepertoireOpening`.

### Componentes Modulares (`frontend/src/components/openings/`)
- **`FocusOpeningPanel.tsx`:** painel verde profundo *"Abertura em foco"* (uma única abertura por frequência × prejuízo, justificativa, próximo passo, score, partidas, barra de progresso e botão **Continuar**).
- **`RepertoireCardsGrid.tsx`:** grade de 2 colunas com cards clicáveis por cor, mini-tabuleiro estático, linha SAN, score, partidas e progresso da trilha.
- **`OpeningTrailBar.tsx`:** trilha horizontal de seções (`completed` ✓ verde / `unlocked` anel dourado / `locked` cadeado SVG), card de detalhe com banner de alerta quando `needs_relearn=True` e faixa de revisão espaçada.
- **`OpeningLearnPanel.tsx`:** sub-aba *Aprender* com tabuleiro interativo (setas verde/dourada), notação clicável, navegação por botões e teclado (`←`/`→`), explicação do lance, **Respostas prováveis do oponente** com barras `%` do Lichess Explorer (+ botão *Atualizar do Lichess*) e CTA **Testar se sei**.
- **`OpeningGolpesPanel.tsx`:** sub-aba *Golpes* filtrada exclusivamente para a abertura selecionada, com tabuleiro sticky, stepper, botão *Minerar golpes das minhas partidas*, ganho esperado, frequência e atalhos *Treinar golpe* / *Ver partida*.
- **`OpeningErrorsPanel.tsx`:** sub-aba *Meus erros* agrupada por FEN, deduplicada dos golpes, selos `.seal` (`amostra pequena · n=X` em dourado / `erro grave único` em terracota), bloco comparativo (*O que você joga* vs *O curso recomenda*), explicação e atalhos *Treinar esta posição* / *Ver partida*.

### Tela & Estilos
- **`frontend/src/screens/OpeningsScreen.tsx`:** reescrita limpa no fluxo **Home ↔ Página da Abertura**. Níveis 1–3 removidos completamente da interface (operam nos bastidores).
- **`frontend/src/styles/app.css`:** estilos editoriais fiéis ao mockup preservando integralmente os tokens de `tokens.css`, incluindo media queries responsivas (`1020px` e `820px`).

---

## 2. Resultados de Verificação

### Build Frontend (`tsc -b && vite build`)
- `npm --prefix frontend run build`: **`✓ built in 664ms`** com **0 erros** (`dist/assets/index-CC3hPXFB.js` 400.85 kB, `dist/assets/index-CaN4-2I7.css` 66.18 kB).
- Compatibilidade total com `App.tsx`, `DashboardScreen`, `GamesScreen` e `DrillsScreen`.

### Próxima Etapa
- **Sprint 15:** implementar `OpeningTestPanel` (*"Testar se sei"* com tabuleiro + 3 botões, oponente automático, placar, desbloqueio da próxima seção e retorno ao aprendizado após 2 erros seguidos no mesmo lance), `ExploreOpeningsSection` (busca, filtros, complexidade, popularidade e adicionar ao repertório) e seção *"Vindo das aberturas"* na aba **04 Treino**.
