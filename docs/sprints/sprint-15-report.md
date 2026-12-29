# Relatório de Entrega — Sprint 15 (Teste "Testar se sei", Explorar & "Vindo das aberturas" no Treino)

- **Data:** 2026-12-29
- **Projeto:** Genius Chess
- **Status:** Concluído e verificado

---

## 1. O que foi entregue

### Modo Interativo "Testar se sei"
- **`frontend/src/components/openings/OpeningTestPanel.tsx`:**
  - Entrada dupla aprovada: **tabuleiro interativo (`chessground`)** (arraste/clique + suporte a promoção) **+ 3 botões "Ou escolha o lance"**.
  - Respostas automáticas do oponente com seta dourada (`opp`), feedback imediato, seta verde (`best`) ao acertar e destaque da peça (`hintSquare`) após 2 erros no mesmo lance.
  - Submissão para `POST /api/openings/{id}/sections/{section_id}/test-result` com placar de lances acertados de primeira.
  - Painel de resultado:
    - Aprovado (**≥ 80%**) → destrava a próxima seção e agenda revisão SRS em **3 dias**.
    - Reprovado → mantém próxima seção bloqueada, lista os lances que escaparam de primeira e agenda revisão para **amanhã**.
    - **Regra pedagógica `needs_relearn=True`:** ao errar o mesmo lance 2× seguidas, prioriza botão **"Voltar para aprender a linha"** destacando exatamente os lances repetidos.

### Explorar Outras Aberturas
- **`frontend/src/components/openings/ExploreOpeningsSection.tsx`:**
  - Busca por nome, ECO ou lance (`q` com debounce), filtros por **Cor** e **Estilo** (`Sólido`, `Posicional`, `Agressivo`, `Gambito`) e botão **Atualizar popularidade (Lichess)**.
  - Cards com complexidade (5 pontos + rótulo), popularidade na faixa de rating, estado salvo (`No repertório · abrir trilha`) e botão **Adicionar ao repertório** criando a abertura com trilha inicial já aberta na seção 1.

### Integração Completa (Aberturas ↔ Treino)
- **`frontend/src/screens/OpeningsScreen.tsx`:** alternância `OpeningLearnPanel` ↔ `OpeningTestPanel` dentro da sub-aba *Aprender e testar*, recarregamento imediato do progresso da trilha após submeter teste, avanço direto à seção recém-destravada e `ExploreOpeningsSection` integrada na Home.
- **`frontend/src/screens/DrillsScreen.tsx` & `frontend/src/App.tsx`:** nova seção **"Vindo das aberturas"** ao final da tela de Treino exibindo vencimento (`hoje` / `amanhã` / `em N dias`), placar do último teste, lances errados, tag `revisar linha` quando `needs_relearn=True`, botão **Treinar** (`trail_section_id`) e link **Voltar para a trilha de Aberturas**.
- **`frontend/src/styles/app.css`:** estilos editoriais fiéis ao mockup para `.test-grid`, `.test-options`, `.test-result`, `.explore-grid`, `.explore-card`, `.complexity`, `.queue-list` e `.relearn-tag`, preservando `tokens.css` e responsividade.

---

## 2. Resultados de Verificação

### Build Frontend (`tsc -b && vite build`)
- `npm --prefix frontend run build`: **`✓ built in 785ms`**, **0 erros** (`dist/assets/index-Do0fwgn7.js` 417.37 kB, `dist/assets/index-B64CGCI2.css` 70.87 kB).

### Testes Backend (`pytest`) & Lint (`ruff`)
- `backend/.venv/bin/pytest -q backend/tests`: **`58 passed, 1 warning in 9.50s`**.
- `backend/.venv/bin/ruff check backend`: **`All checks passed!`**.

---

## 3. Resumo das Sprints 12–15 (Redesenho Completo)
1. **Sprint 12:** Guardas de amostra (`n≥5`, `3–4` com selo, `≤2` fora salvo exceção `≥300 cp`), shrinkage + sinal correto no Nível 2, agrupamento por sistema do jogador (`opening_systems.py`) e deduplicação `crushing_lines` vs Nível 1.
2. **Sprint 13:** Tabelas `repertoire_openings`, `opening_trail_sections` e `opening_section_tests`, catálogo `opening_trails_catalog.json` (25 aberturas validadas), endpoints REST e integração `trail_sec:<id>` no SRS + crédito em partida real.
3. **Sprint 14:** Nova aba **03 Aberturas** (Foco, Repertório por cor, Trilha sequencial, *Aprender*, *Golpes* e *Meus erros*); Níveis 1–3 removidos da UI.
4. **Sprint 15:** Teste interativo **"Testar se sei"** (tabuleiro + botões, regra de retorno ao aprendizado após 2 erros seguidos no mesmo lance), **"Explorar outras aberturas"** e bloco **"Vindo das aberturas"** na aba **04 Treino**.
