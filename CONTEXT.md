# CONTEXT.md — Lotus Local Trainer

## 1. Visão geral do projeto
Aplicação web local (MVP estilo **Lotus Chess**) para **estudo pessoal de xadrez**, conectada à API pública do **Chess.com**. O objetivo é importar partidas do próprio usuário, identificar pontos fracos separados por **abertura, meio-jogo e final**, transformar erros em *drills* / revisão espaçada e **recomendar aberturas compatíveis com o estilo e o repertório já jogado**.

## 2. Ambiente e stack
- **OS alvo:** Ubuntu Linux (navegador: Microsoft Edge em `localhost:8080`)
- **Backend:** Python 3.12+, **FastAPI**, **Uvicorn**, **`httpx`** (`AsyncClient` reutilizado via *lifespan* para buscar partidas)
- **Xadrez & PGN:** **`python-chess`** (validação, parser PGN, normalização FEN e interface UCI)
- **Engine:** **Stockfish** local (pacote do sistema via `chess.engine.Popen_uci`) rodando em fila/worker assíncrono para não bloquear requests HTTP
- **Banco de dados:** **SQLite** (arquivo único local)
- **Frontend (MVP):** Vite + TypeScript + React + `chess.js` + `chessground` (ou `react-chessboard`)
- **CORS:** restrito a `http://localhost:8080` e `http://127.0.0.1:8080`

## 3. Integração Chess.com
- Sem OAuth/API Key (usa apenas `username` público)
- Sempre enviar `User-Agent` descritivo (ex.: `LotusLocalTrainer/0.1 (contact: ...)`)
- Endpoints:
  - `GET https://api.chess.com/pub/player/{username}/games/archives`
  - `GET https://api.chess.com/pub/player/{username}/games/{YYYY}/{MM}`
- Filtros padrão: `rules == "chess"`; priorizar `rapid` e `blitz` (evitar distorção de `bullet` na análise principal)
- Sincronização idempotente (não reimportar partidas já salvas)

## 4. Arquitetura de análise e classificação de fases
Separação baseada no estado do tabuleiro (`python-chess`), não em número fixo de lances:
- **Abertura:** enquanto estiver dentro da árvore ECO/repertório ou até ~lance 10–12 com desenvolvimento incompleto. Métricas: erros precoces (`cp_loss >= 120`), avaliação média ao sair da abertura e score por ECO/cor.
- **Meio-jogo:** após a abertura enquanto houver material relevante (ex.: damas presentes ou soma de peças menores/torres acima do limiar). Métricas: **ACPL**, *blunders* táticos (`>= 200 cp`) e chances perdidas.
- **Final:** damas trocadas e material abaixo do limiar. Métricas: taxa de conversão de vantagens (`>= +1.5` que viraram empate/derrota) e defesa de posições inferiores.

## 5. Recomendador de aberturas (baseado no que já jogo)
Três níveis de recomendação (menor → maior atrito):
1. **Ajuste de lance:** mantém a abertura atual, trocando apenas o lance com maior `cp_loss` médio por uma linha melhor na mesma posição (`fen_before`).
2. **Transposição / variante irmã:** reaproveita os primeiros 2–4 lances já jogados (mesmo prefixo `1.e4`, `1.d4`, etc.).
3. **Nova abertura compatível com o perfil:** só sugerida se a abertura atual tiver amostra mínima (ex.: >= 10 jogos) e desempenho consistentemente ruim.

Perfil inferido pelas métricas:
- ACPL baixo no meio-jogo + boa conversão em finais → linhas **sólidas/estruturais**
- Muitos *blunders* táticos ou pressão de tempo → linhas de **sistema/baixa complexidade**
- Bom desempenho tático com damas no tabuleiro → linhas **dinâmicas/agressivas**

## 6. Esquema inicial do SQLite
- `games`: `id`, `source`, `external_id`, `pgn_raw`, `white`, `black`, `user_color`, `time_class`, `result`, `eco`, `played_at`
- `game_moves`: `id`, `game_id`, `ply`, `phase`, `fen_before`, `played_uci`, `best_uci`, `eval_before_cp`, `eval_after_cp`, `cp_loss`, `is_user_move`
- `positions`: `fen_key` (sem contadores de empate para agrupar transposições), `eco`, `move_san`, `eval_cp`, `mate_in`, `best_move_uci`
- `repertoire_lines`: `id`, `side`, `name`, `root_fen`, `moves_uci_json`, `notes`
- `review_items` (SRS): `id`, `kind` (`opening_line` | `tactic` | `game_blunder` | `endgame`), `ref_id`, `ease`, `interval_days`, `due_at`, `streak`
- `opening_catalog`: `id`, `eco`, `name`, `side`, `root_moves_uci`, `fen_key`, `style_tags_json`, `complexity`, `short_plan`
- `weakness_snapshots` (opcional): `period`, `phase`, `eco`, `side`, `games_count`, `avg_cp_loss`, `blunder_rate`, `conversion_rate`

## 7. Escopo imediato (próximo passo no IDE)
1. Estruturar o repositório (`backend/`, `frontend/`, `data/`).
2. Criar inicialização do SQLite e cliente `httpx` para importar partidas do Chess.com.
3. Implementar o classificador de fases + worker de análise com Stockfish.
4. Gerar o primeiro relatório de fraquezas (abertura, meio-jogo e final) e recomendações de aberturas no terminal/endpoint antes de polir a UI.

## 8. Fora de escopo no MVP
- Multiplayer online, contas/autenticação, nuvem/Docker obrigatório e app mobile nativo.