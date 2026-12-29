# Plano de Evolução — Sprints 12 a 15 (Redesenho da Aba 03 Aberturas)

- **Data:** 2026-12-29
- **Status:** Aprovado pelo usuário
- **Referência visual:** Mockup "Genius Chess — Design do Front-end" (aba Aberturas nova), mantendo o design system atual (`tokens.css`).

## Decisões Aprovadas

1. **Guarda de amostra (Nível 1 & Meus erros):**
   - `n >= 5`: recomendação plena (`is_small_sample = False`).
   - `3 <= n <= 4`: exibida com selo explícito `amostra pequena · n=X`.
   - `n <= 2`: excluída por padrão — **exceção única:** erro catastrófico (`max_cp_loss >= 300`, ex.: pendurar dama ou peça limpa), exibido mesmo com `n=1` ou `n=2`, rotulado **`erro grave único`**.
2. **Critério do teste "Testar se sei":**
   - Aprovação em **80% de acertos de primeira** (`max(1, round(total * 0.8))`).
   - Revisão espaçada (SRS): aprovado agenda em **3 dias**; reprovado agenda para **amanhã**.
   - **Refinamento pedagógico:** errar o **mesmo lance 2 vezes seguidas** no teste sinaliza que o conceito não foi aprendido (não apenas esquecido) e retorna o usuário para a visão de **aprendizado** da seção.
3. **Entrada do teste:**
   - Manter **tabuleiro interativo (`chessground`) + 3 botões "Ou escolha o lance"** (memória motora/visual no arrasto + acessibilidade rápida contra erro de clique/mobile).

## Fases (Sprints)

| Sprint | Escopo | Entregáveis |
| :--- | :--- | :--- |
| **Sprint 12** | **Correções de Dados & Sistemas do Jogador** | Guarda de amostra + shrinkage em Nível 1/2, correção de sinal do ganho estimado no Nível 2, `opening_systems.py` agrupando pelo sistema do jogador (ignorando desvios do oponente), deduplicação `crushing_lines` vs Nível 1. |
| **Sprint 13** | **Trilhas, Progresso, Testes & SRS no Backend** | Tabelas `repertoire_openings`, `opening_trail_sections`, `opening_section_tests`; catálogo `opening_trails_catalog.json`; endpoints `/api/openings/hub`, `/explore`, `/repertoire-openings`, `/{id}`, `/{id}/sections/{sec}`, `/{id}/sections/{sec}/test-result`; integração `trail_sec:<id>` no SRS + bloco *Vindo das aberturas* + crédito em partida real. |
| **Sprint 14** | **Nova Aba 03 Aberturas (Home, Trilha, Aprender, Golpes, Meus Erros)** | `FocusOpeningPanel`, `RepertoireCardsGrid`, `OpeningTrailBar`, `OpeningLearnPanel` (com respostas prováveis do Explorer), `OpeningGolpesPanel`, `OpeningErrorsPanel`. Níveis 1–3 removidos da UI (ficam nos bastidores). |
| **Sprint 15** | **Teste "Testar se sei", Explorar & Aba 04 Treino** | `OpeningTestPanel` interativo (tabuleiro + botões, retorno ao aprendizado após 2 erros seguidos no mesmo lance), `ExploreOpeningsSection` (busca, filtros, complexidade, popularidade, adicionar ao repertório) e seção *Vindo das aberturas* em `DrillsScreen`. |
