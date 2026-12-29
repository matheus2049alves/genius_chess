# ADR-0005: Sistema de Design Editorial do Frontend (`Genius Chess`)

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
Para a Sprint 5, o usuário forneceu um mockup visual editorial para o frontend do **Genius Chess**, priorizando leitura calma, sobriedade e foco no tabuleiro ("clube de xadrez, não startup"). Precisamos registrar as decisões de UI, paleta, tipografia e interação com o backend.

## Decisão
1. **Marca:** `Genius Chess` (sidebar, título da aba e rodapé).
2. **Paleta de cores:**
   - Superfícies: Papel externo `#EAE5D8`, folha principal `#F8F5EE`, secundária `#F1EDE1`, divisórias `#DDD5C3` / `#C9C0AA`.
   - Tinta: `#1E221E` (principal), `#454A43` (secundária), `#7A7D72` (muted).
   - Lateral escura única: `#1E2A22`.
   - Acento único de acerto/ação: `#2E5A44` (suave `#E3E9DF`).
   - Erro medido: `#A8442A` (suave `#F3E2DA`).
   - Dica pontual: `#9A7A2E`.
   - Tabuleiro: `#ECE0C6` (clara) e `#56755F` (escura).
3. **Tipografia fixa em 3 vozes:**
   - `Newsreader`: títulos, KPIs grandes e vereditos em itálico.
   - `IBM Plex Sans`: corpo de texto e interface (`15px`, entrelinha `1.5`).
   - `IBM Plex Mono`: notação SAN/UCI, avaliações, `cp`, ECO e rótulos em caixa alta com números tabulares.
4. **Estrutura de navegação:** 3 telas diretas (`01 Fraquezas`, `02 Aberturas`, `03 Treino`), sem tela de guia de estilo dentro do app.
5. **Componente de tabuleiro:** `chessground` + `chess.js` em vez de glifos Unicode estáticos, mantendo exatamente a paleta `#ECE0C6` / `#56755F` e setas terracota/verde, habilitando drag-and-drop, promoção e validação legal instantânea.
6. **Princípio de interação em drills (SRS):** validação local imediata contra `best_uci` para feedback instantâneo e tentativas múltiplas, seguida de escolha explícita SM-2 (`Errei / Difícil / Bom / Fácil`) enviada a `POST /api/reviews/{id}/answer` com `quality_override`.

## Consequências
- **Positivas:** estética coesa e legível para estudo diário; zero poluição visual de dashboard SaaS; tabuleiro profissional com interatividade completa.
- **Negativas / Trade-offs:** Google Fonts exigem rede para carregar as famílias originais (com fallbacks seguros `Georgia`, `-apple-system`, `monospace` quando offline).

## Alternativas Consideradas
- **`react-chessboard`:** descartado em favor do `chessground` pela melhor renderização de setas, destaques e experiência mais próxima do Lichess.
- **Manter seletor de tipografia em produção:** descartado por escolha do usuário após definir `Newsreader + IBM Plex Sans + IBM Plex Mono`.
