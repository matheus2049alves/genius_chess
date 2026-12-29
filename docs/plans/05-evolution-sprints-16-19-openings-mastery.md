# Plano de Evolução — Sprints 16 a 19 (Domínio Profundo de Aberturas)

- **Data:** 2026-12-29
- **Status:** Aprovado pelo usuário
- **Referência:** Análise profunda de estudo de aberturas + decisões de produto aprovadas antes da Sprint 16.

## Decisões Aprovadas

1. **Modelo híbrido de conteúdo:** catálogo curado profundo para as aberturas principais + construtor local automático (`RepertoireTreeBuilder` via Lichess Explorer no Elo real do ritmo + Stockfish MultiPV `practical_score.py` + `opening_explainer.py` + arquétipos estruturais) para qualquer abertura sem cair em fallback raso.
2. **Fim do cadeado sequencial (`locked`):** todos os capítulos e variantes ficam abertos para consulta e estudo imediato, substituindo o bloqueio por **Estado de Domínio por Ramo** (`unseen` → `studied` → `tested` → `mastered`) com recomendação de próximo passo.
3. **Remoção da múltipla escolha no teste:** remover os 3 botões *"Ou escolha o lance"* em `OpeningTestPanel.tsx`, priorizando *active recall* puro no tabuleiro com dicas conceituais graduais e tolerância inteligente a lances equivalentes (`cp_loss <= 15`).
4. **Ordem de execução:** sequencial (**Sprint 16 → Sprint 17 → Sprint 18 → Sprint 19**), com migrações SQLite aditivas, ADRs numerados (`0016`–`0019`) e relatórios em `docs/sprints/`.

## Fases (Sprints)

| Sprint | Escopo | Entregáveis |
| :--- | :--- | :--- |
| **Sprint 16** | **Camada Conceitual ("Ideias & Estrutura") & Elo Dinâmico** | `pawn_structures_catalog.json` (12 arquétipos validados via `python-chess`), `opening_structures.py`, setas/casas semânticas em `ChessBoard.tsx`, sub-aba **Ideias & Estrutura** (`OpeningIdeasPanel.tsx`) e Elo real dinâmico por ritmo (`rapid` vs `blitz`). |
| **Sprint 17** | **Árvore Viva em Camadas, Motor Híbrido & Fim do Cadeado** | Catálogo v2 em camadas (`trunk`, `main_variant`, `anti_system`) cobrindo desvios reais (ex.: Bowdler `2.Bc4`, McDonnell `2.f4`), `opening_explainer.py`, `repertoire_tree_builder.py`, bifurcações contrastivas clicáveis e estados de domínio livres. |
| **Sprint 18** | **Auditoria de Cobertura Real (*Gap Analysis*)** | `repertoire_coverage.py` auditando todas as partidas analisadas contra a árvore do repertório, `% de Cobertura`, estatísticas pessoais por nó e painel **Maiores Buracos Reais** com expansão em 1 clique. |
| **Sprint 19** | **Active Recall Puro, Bifurcações Intercaladas & Sparring** | Teste sem múltipla escolha (dicas em 2 estágios + equivalentes `cp_loss <= 15`), **Teste Intercalado da Abertura**, SRS iniciando no `critical_ply_offset` e **Sparring de Abertura (12 lances)**. |
