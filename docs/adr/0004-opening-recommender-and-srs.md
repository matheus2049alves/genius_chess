# ADR-0004: Catálogo ECO, Recomendador em 3 Níveis e Drills SRS (SM-2)

- **Status:** Aceito
- **Data:** 2026-12-28

## Contexto
Com o diagnóstico por fase e o perfil de jogo inferido prontos na Sprint 3 (`weakness_report.py`), precisamos transformar esses dados em duas alavancas práticas de evolução pessoal:
1. Recomendações de abertura em **atrito progressivo** (menor → maior mudança no repertório já jogado).
2. Revisão espaçada (**SRS**) gerada automaticamente a partir dos erros reais e linhas salvas no repertório.

## Decisão
1. **Catálogo ECO curado (`backend/app/data/opening_catalog.json`):**
   - Armazena `root_moves_uci`, `eco`, `name`, `side`, `style_tags`, `complexity` e `short_plan`.
   - No *seed* idempotente (`seed_opening_catalog`, executado no `lifespan` do FastAPI e nos comandos CLI `recommend`/`drills`), **todo lance é validado via `python-chess`** e a `fen_key` normalizada (4 primeiros campos) é calculada automaticamente.
2. **Recomendador em 3 níveis (`recommender.py`):**
   - **Nível 1 — Ajuste de lance (menor atrito):** agrupa erros em `phase='opening'` por `(user_color, fen_key, played_uci)`. Sugere trocar apenas o lance por `best_uci` quando houver recorrência (`>= 2` ocorrências com `avg_cp_loss >= 60`) ou erro grave isolado (`>= 120 cp`).
   - **Nível 2 — Transposição / Variante irmã (atrito médio):** para aberturas abaixo do esperado (`games >= 2` e `score < 50%` ou `avg_exit_eval < -25 cp` ou `early_mistakes/jogo >= 0.75`), reaproveita o prefixo de `1–4` meios-lances mais jogado pelo usuário e busca alternativas no catálogo compatíveis com as tags do perfil inferido.
   - **Nível 3 — Nova abertura compatível (maior atrito):** travado por guarda estrita de amostra mínima (`games_count >= 10`) **e** desempenho consistentemente ruim (`score < 45%` e (`avg_exit_eval < -40 cp` ou `early_mistakes/jogo >= 0.8`)). Quando não elegível, devolve lista vazia e um aviso explícito (`level3_gate_notice`).
3. **Drills & SM-2 simplificado (`srs_service.py`):**
   - `ref_id` determinístico e único por `(kind, ref_id)`:
     - `move:<game_move_id>` para erros reais (`opening_line`, `tactic`, `game_blunder`, `endgame`).
     - `rep:<repertoire_line_id>:<ply_idx>` para lances do usuário em `repertoire_lines`.
   - Fórmula SM-2:
     - `quality < 3`: `streak = 0`, `interval_days = 1`, `ease = max(1.3, ease - 0.2)`.
     - `quality >= 3`: `streak += 1`, `interval = 1` (1º acerto), `6` (2º acerto) ou `round(interval * ease)` (3º+), ajuste clássico de `ease` com piso `1.3`.

## Consequências
- **Positivas:** recomendações respeitam o repertório existente, evitam trocas precoces por ruído estatístico e transformam automaticamente erros reais em *drills* idempotentes.
- **Negativas / Trade-offs:** o catálogo inicial curado (~44 linhas) cobre as famílias principais; pode ser expandido incrementalmente em JSON sem alterar código.

## Alternativas Consideradas
- **Sugerir troca de abertura logo após 2–3 derrotas:** descartado por gerar ruído e atrito desnecessário (falso positivo estatístico).
- **Armazenar `fen_key` manualmente no JSON:** descartado por risco de erro de digitação; derivar via `python-chess` garante consistência total.
