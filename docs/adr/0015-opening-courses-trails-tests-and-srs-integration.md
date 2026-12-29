# ADR-0015: Cursos de Aberturas, Trilhas Sequenciais, Testes e Integração SRS

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
A aba **03 Aberturas** deixará de expor diretamente os Níveis 1–3 de recomendação e passará a operar como um curso focado do repertório do usuário: uma **Abertura em foco**, cards agrupados por cor/sistema, **trilha sequencial de seções** desbloqueáveis via teste no tabuleiro, sub-abas *Aprender / Golpes / Meus erros*, **Explorar outras aberturas** e integração direta com a aba **04 Treino**.

## Decisão
1. **Migração SQLite aditiva em `schema.sql`:**
   - `repertoire_openings`: sistemas ativos no repertório do usuário (`UNIQUE(side, slug)`), auto-detectados a partir das partidas ou adicionados via *Explorar*.
   - `opening_trail_sections`: seções ordenadas (`UNIQUE(opening_id, order_index)`) com estado `locked | unlocked | completed`, `best_score`, `total_user_moves` e `attempts_count`.
   - `opening_section_tests`: histórico de cada teste *"Testar se sei"*, incluindo `missed_moves_json`, `needs_relearn` e `repeated_missed_json`.
2. **Catálogo curado e validado (`opening_trails_catalog.json`):**
   - Trilhas completas de 8 seções para `siciliana` (pretas) e `italiana` (brancas), e trilhas iniciais de 3 seções (*Fundamentos*, *Linha principal*, *Consolidação*) para os demais sistemas do catálogo.
   - Qualquer sistema fora do JSON recebe trilha determinística de 3 seções derivada de `root_moves_uci`.
3. **Regra pedagógica do teste e revisão espaçada:**
   - Aprovação com **80% de acertos de primeira** (`max(1, round(total * 0.8))`).
   - **Aprovado:** marca seção como `completed`, destrava a próxima seção e agenda `review_items` (`ref_id = "trail_sec:<section_id>"`) para **3 dias** (crescendo via SM-2 nas revisões seguintes).
   - **Reprovado:** mantém próxima seção bloqueada e agenda para **amanhã** (`interval_days = 1`, `streak = 0`).
   - **Regra de re-aprendizado:** se o usuário errar **o mesmo lance 2 vezes seguidas** (interseção entre `missed_moves` do teste atual e do imediatamente anterior), `needs_relearn = True` e a UI orienta retornar à visão de *Aprender*.
4. **Integração bidirecional com a aba 04 Treino:**
   - `GET /api/reviews/daily-session` expõe `opening_trail_reviews` (*"Vindo das aberturas"*) com placar, lances errados e vencimento.
   - `POST /api/reviews/focus` aceita `trail_section_id`.
   - `credit_reviews_from_game` reconhece `trail_sec:<section_id>` e concede crédito SM-2 automático (`quality=4`) ao acertar posição da seção em nova partida real.

## Consequências
- **Positivas:** progresso persistente e verificável por seção, integração natural com o motor SM-2 existente sem duplicar infraestrutura de SRS, e zero quebra das tabelas/endpoints anteriores.
- **Negativas / Trade-offs:** `GET /api/openings/hub` sincroniza de forma idempotente os sistemas jogados para `repertoire_openings`, adicionando uma escrita leve apenas quando surge sistema novo.

## Alternativas Consideradas
- *Criar fila de revisão separada para aberturas:* rejeitado porque fragmentaria o hábito diário e perderia o crédito automático em partida real já implementado em `review_items` + `srs_ingame_credits`.
