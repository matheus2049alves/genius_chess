# Plano Mestre por Sprints — Lotus Local Trainer

## Visão Geral e Objetivo
Construir o MVP local do **Lotus Local Trainer** conforme definido em [CONTEXT.md](../../CONTEXT.md): uma aplicação web local para estudo pessoal de xadrez integrada à API pública do **Chess.com** (conta alvo inicial: `Drunk_Magnus77`), capaz de:
1. Importar partidas de forma idempotente (`rapid` e `blitz` como foco principal).
2. Classificar cada lance por fase real do tabuleiro (**abertura**, **meio-jogo** e **final**) e analisar com **Stockfish** em fila assíncrona.
3. Gerar diagnóstico quantitativo de fraquezas por fase e por ECO/cor, inferindo o perfil de jogo do usuário.
4. Recomendar aberturas em **3 níveis de atrito** (ajuste de lance → variante irmã/transposição → nova abertura compatível com o perfil).
5. Transformar erros e linhas de abertura em *drills* com revisão espaçada (SRS) e exibir tudo em uma interface local em `http://localhost:8080`.

```mermaid
flowchart LR
    CC["Chess.com Public API"] --> Sync["Sync Service (httpx)"]
    Sync --> DB[("SQLite (data/lotus.db)")]
    DB --> Queue["Async Analysis Worker"]
    Queue --> SF["Stockfish UCI (local)"]
    SF --> DB
    DB --> Analytics["Phase & Weakness Analyzer"]
    Analytics --> Rec["3-Level Opening Recommender"]
    Analytics --> SRS["Drills / SRS Engine"]
    Rec --> API["FastAPI (localhost:8000)"]
    SRS --> API
    API --> UI["React + Vite + Chessground (localhost:8080)"]
```

---

## Notas do Ambiente Local
- **Python 3.14.4:** instalado no Ubuntu (`python3-venv` e `python3-pip` não estão instalados via `apt`, mas há wheels locais de `pip` e `setuptools` em `/usr/share/python-wheels/`).
- **Stockfish:** pacote `stockfish` (`17-1build1`) disponível via `apt` (instala em `/usr/games/stockfish`). Instalação adiada para a **Sprint 2**, sem bloquear as Sprints 0 e 1.
- **Node.js `v26.15.0`:** disponível em `~/.nvm` (usado na **Sprint 5**).
- **CORS:** restrito a `http://localhost:8080` e `http://127.0.0.1:8080`.
- **`User-Agent` padrão:** `LotusLocalTrainer/0.1 (user: Drunk_Magnus77)`.

---

## Arquitetura de Diretórios Alvo

```text
genius_chess/
├── CONTEXT.md
├── .gitignore
├── .env.example
├── docs/
│   ├── README.md
│   ├── plans/
│   │   └── 00-master-sprint-plan.md
│   ├── adr/
│   │   ├── 0000-template.md
│   │   └── 0001-local-stack-and-database-schema.md
│   └── sprints/
│       └── sprint-00-01-report.md
├── data/
│   ├── .gitkeep
│   └── lotus.db                    # SQLite local (ignorado no git)
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                 # FastAPI app, CORS, lifespan (httpx + worker)
│   │   ├── config.py               # Settings (.env: DB_PATH, STOCKFISH_PATH, etc.)
│   │   ├── db/
│   │   │   ├── database.py         # Conexão SQLite (WAL, FK), helpers transacionais
│   │   │   └── schema.sql          # DDL das 7 tabelas + índices
│   │   ├── services/
│   │   │   ├── chesscom_client.py  # Cliente httpx assíncrono (archives + games)
│   │   │   ├── pgn_parser.py       # Parser python-chess + fen_key normalizada
│   │   │   ├── sync_service.py     # Sincronização idempotente
│   │   │   ├── phase_classifier.py # Classificador Abertura / Meio-jogo / Final
│   │   │   ├── engine.py           # Interface Engine + Stockfish UCI + FakeEngine
│   │   │   ├── analysis_worker.py  # Fila assíncrona + cálculo de cp_loss
│   │   │   ├── weakness_report.py  # Métricas por fase, snapshots e perfil do jogador
│   │   │   ├── opening_catalog.py  # Carga/consulta do catálogo ECO
│   │   │   ├── recommender.py      # Recomendador de aberturas em 3 níveis
│   │   │   └── srs_service.py      # Gerador de drills e algoritmo SM-2
│   │   ├── routers/
│   │   │   ├── sync.py
│   │   │   ├── games.py
│   │   │   ├── analysis.py
│   │   │   ├── analytics.py
│   │   │   ├── openings.py
│   │   │   └── reviews.py
│   │   ├── schemas/                # Modelos Pydantic de request/response
│   │   ├── data/
│   │   │   └── opening_catalog.json
│   │   └── cli.py                  # Comandos de terminal (init-db, sync, stats, analyze, report, recommend)
│   └── tests/
└── frontend/                       # Sprint 5 (Vite + React + TS em localhost:8080)
```

---

## Visão Geral das Sprints

| Sprint | Foco Principal | Entregável Concreto |
| :--- | :--- | :--- |
| **Sprint 0** | Fundação, Documentação, Ambiente & SQLite | Repositório estruturado, `docs/`, `.venv`, DDL das 7 tabelas, FastAPI + `/api/health` |
| **Sprint 1** | Ingestão Chess.com & Parser PGN | Sync idempotente de `Drunk_Magnus77` via CLI/API (`rapid`/`blitz`) |
| **Sprint 2** | Classificador de Fases & Worker Stockfish | Stockfish local rodando em fila assíncrona populando `game_moves` e `positions` |
| **Sprint 3** | Diagnóstico de Fraquezas & Perfil | Relatório completo por fase (Abertura / Meio-jogo / Final) e perfil no terminal/API |
| **Sprint 4** | Recomendador (3 Níveis) & Drills SRS | Sugestões de aberturas em 3 níveis + catálogo ECO + filas SM-2 |
| **Sprint 5** | Frontend MVP (`localhost:8080`) | Dashboard de fraquezas, recomendador com tabuleiro e sessão de drills interativos |

---

## Detalhamento por Sprint e Fase

### Sprint 0 — Fundação, Ambiente & Esquema SQLite
**Objetivo:** Deixar o repositório estruturado, documentação de engenharia organizada, ambiente Python isolado funcionando, banco SQLite inicializado com o schema completo e servidor FastAPI respondendo com CORS restrito.

#### Fase 0.1 — Ambiente, Documentação e Estrutura do Repositório
- Criar `.gitignore` (ignorando `data/*.db`, `.venv/`, `__pycache__/`, `node_modules/`, `.env`), `.env.example` e diretórios `backend/`, `frontend/`, `data/`, `docs/`.
- Organizar a pasta `docs/` com `README.md`, `plans/`, `adr/` (incluindo template e ADR-0001) e `sprints/`.
- Configurar ambiente Python virtual em `backend/.venv` e criar `backend/pyproject.toml` com `fastapi`, `uvicorn[standard]`, `httpx`, `python-chess`, `pydantic-settings`, `aiosqlite`, além de `pytest`, `pytest-asyncio` e `ruff`.

#### Fase 0.2 — Esquema SQLite Completo (`backend/app/db/`)
- Criar `schema.sql` com as 7 tabelas do `CONTEXT.md`, chaves estrangeiras, `UNIQUE` para idempotência e índices:
  1. `games` (`UNIQUE(source, external_id)` + `opening_name`, `analysis_status`, `analyzed_at`, `created_at`).
  2. `game_moves` (FK `games(id) ON DELETE CASCADE`, `UNIQUE(game_id, ply)`).
  3. `positions` (`fen_key PRIMARY KEY` sem contadores de empate/lance, `updated_at`).
  4. `repertoire_lines`.
  5. `review_items` (`kind` em `'opening_line' | 'tactic' | 'game_blunder' | 'endgame'`, `UNIQUE(kind, ref_id)`).
  6. `opening_catalog` (`UNIQUE(side, root_moves_uci)`).
  7. `weakness_snapshots`.
- Criar `database.py` com inicialização idempotente, `PRAGMA journal_mode=WAL` e `PRAGMA foreign_keys=ON`.

#### Fase 0.3 — Esqueleto FastAPI & Lifespan
- Criar `config.py` com leitura tipada de variáveis de ambiente.
- Criar `main.py` com `lifespan`, `CORSMiddleware` restrito a `http://localhost:8080` e `http://127.0.0.1:8080`, e `GET /api/health`.

#### Fase 0.4 — Verificação da Sprint 0
- Teste automatizado validando criação das 7 tabelas, constraints `UNIQUE`/FK e resposta de `/api/health` e CORS.

---

### Sprint 1 — Integração Chess.com & Ingestão Idempotente de Partidas
**Objetivo:** Importar partidas reais de `Drunk_Magnus77` da API pública do Chess.com sem duplicatas, filtrando variantes e normalizando metadados e PGN com `python-chess`.

#### Fase 1.1 — Cliente `httpx` para API Pública do Chess.com
- `backend/app/services/chesscom_client.py` reutilizando `httpx.AsyncClient` no `lifespan`, enviando `User-Agent` descritivo.
- `get_archives(username)` e `get_monthly_games(archive_url)` com retry/backoff em HTTP `429`/`5xx` e respeito a `Retry-After`.

#### Fase 1.2 — Parser PGN e Normalização de FEN (`python-chess`)
- `backend/app/services/pgn_parser.py` com `normalize_fen_key(board)` (4 primeiros campos do FEN), `extract_opening_name`, `extract_user_outcome` e `parse_chesscom_game`.

#### Fase 1.3 — Serviço de Sincronização Idempotente, CLI e Endpoints
- `backend/app/services/sync_service.py`: filtra `rules == "chess"` e `time_classes` padrão `("rapid", "blitz")`, `months_limit` padrão `12` (`0` ou `None` para todos os arquivos) e usa `INSERT OR IGNORE`.
- Endpoints `POST /api/sync`, `GET /api/games`, `GET /api/games/{game_id}`.
- CLI `python -m app.cli` (`init-db`, `sync`, `stats`).

#### Fase 1.4 — Verificação da Sprint 1
- Testes unitários com `httpx.MockTransport` validando `User-Agent`, filtros, parser e idempotência.
- Smoke test real importando partidas de `Drunk_Magnus77` e confirmando 0 duplicatas na 2ª execução.

---

### Sprint 2 — Classificador de Fases & Worker Assíncrono do Stockfish
**Objetivo:** Instalar o Stockfish local, classificar cada lance em abertura/meio-jogo/final usando o estado do tabuleiro e processar análises em fila assíncrona sem bloquear o FastAPI.

#### Fase 2.1 — Stockfish Local & Abstração de Engine
- Instalar `stockfish` via `apt` (`sudo apt update && sudo apt install -y stockfish`) ou apontar `STOCKFISH_PATH`.
- Criar protocolo `ChessEngine`, `StockfishEngine` (via `chess.engine.popen_uci` assíncrono) e `FakeEngine` para testes.
- Normalizar scores de mate para cálculo estável de `cp_loss`.

#### Fase 2.2 — Classificador de Fases Baseado no Tabuleiro
- Transição monotônica `opening -> middlegame -> endgame`:
  - **Abertura:** enquanto `fen_key` existir no catálogo/repertório ou `fullmove <= 12` com desenvolvimento incompleto.
  - **Final:** damas trocadas e material não-peão restante abaixo do limiar (`<= 24` pts somando ambos os lados).
  - **Meio-jogo:** intervalo intermediário.

#### Fase 2.3 — Fila Assíncrona de Análise & Persistência
- `AnalysisQueueWorker` no `lifespan` (`asyncio.Queue`) com cache em `positions` e reaproveitamento de `eval_after` como `eval_before` do próximo lance.
- Endpoints `POST /api/analysis/enqueue`, `GET /api/analysis/status` e CLI `analyze`.

#### Fase 2.4 — Verificação da Sprint 2
- Testes unitários do `phase_classifier` e do `analysis_worker` com `FakeEngine`.
- Teste real com Stockfish em lote de partidas de `Drunk_Magnus77`.

---

### Sprint 3 — Motor de Diagnóstico de Fraquezas & Perfil do Jogador
**Objetivo:** Transformar os lances analisados em métricas claras por **abertura**, **meio-jogo** e **final**, inferir o perfil de jogo e gerar o primeiro relatório via CLI e API.

#### Fase 3.1 — Cálculo de Métricas por Fase e por ECO/Cor
- **Abertura:** erros precoces (`cp_loss >= 120`), avaliação média ao sair da abertura e score por `(eco, user_color)`.
- **Meio-jogo:** ACPL, *blunders* táticos (`cp_loss >= 200`) e chances perdidas (`eval_before >= +200` com `cp_loss >= 150`).
- **Final:** taxa de conversão (`>= +150 cp`) e taxa de defesa (`<= -150 cp`).

#### Fase 3.2 — Inferência de Perfil de Jogo & Snapshots
- Perfis explicáveis: **Sólido/Estrutural**, **Sistema/Baixa complexidade**, **Dinâmico/Agressivo**.
- Persistência em `weakness_snapshots`.

#### Fase 3.3 — Endpoints & Relatório no Terminal
- `GET /api/analytics/weaknesses`, `POST/GET /api/analytics/snapshots` e CLI `report`.

#### Fase 3.4 — Verificação da Sprint 3
- Testes unitários com datasets sintéticos + validação do relatório real de `Drunk_Magnus77`.

---

### Sprint 4 — Catálogo de Aberturas, Recomendador em 3 Níveis & Sistema de Drills / SRS
**Objetivo:** Recomendar melhorias de abertura respeitando o repertório já jogado (menor → maior atrito) e transformar automaticamente erros recorrentes em *drills* de repetição espaçada.

#### Fase 4.1 — Catálogo ECO Inicial (`opening_catalog`) & Repertório
- Criar `opening_catalog.json` (~40–60 linhas principais) com loader idempotente e CRUD de `repertoire_lines`.

#### Fase 4.2 — Recomendador de Aberturas em 3 Níveis
- **Nível 1 — Ajuste de lance:** troca do lance de maior `cp_loss` médio por `best_uci` na mesma posição.
- **Nível 2 — Transposição / Variante irmã:** reaproveita prefixo de 2–4 meios-lances compatível com o perfil.
- **Nível 3 — Nova abertura compatível:** apenas se abertura atual tiver amostra mínima (`>= 10` jogos) e desempenho consistentemente ruim.

#### Fase 4.3 — Motor de Drills & Revisão Espaçada (SRS)
- Geração idempotente de `review_items` (`opening_line`, `tactic`, `game_blunder`, `endgame`) e algoritmo SM-2 simplificado.

#### Fase 4.4 — Endpoints REST, CLI & Verificação da Sprint 4
- `/api/openings/recommendations`, `/api/openings/catalog`, `/api/repertoire`, `/api/reviews/*` e CLI `recommend`.

---

### Sprint 5 — Frontend MVP (Vite + React + TypeScript em `localhost:8080`)
**Objetivo:** Construir interface web local limpa em `http://localhost:8080` (Microsoft Edge no Ubuntu) consumindo a API do backend.

#### Fase 5.1 — Bootstrap Frontend & Camada de API
- Inicializar `frontend/` (Vite + React + TS) em `localhost:8080` com `chess.js` + `chessground`.

#### Fase 5.2 — Tela 1: Dashboard de Fraquezas & Controle de Sync/Análise
- Controles de sync/análise com progresso em tempo real, filtros, cards por fase, perfil inferido e tabela ECO/cor.

#### Fase 5.3 — Tela 2: Recomendador de Aberturas & Repertório
- Abas para os 3 níveis com preview no tabuleiro (setas de erro e melhor lance) e ação de salvar no repertório.

#### Fase 5.4 — Tela 3: Sessão de Drills / Revisão Espaçada (SRS) & Verificação Ponta a Ponta
- Treino interativo com fila `due`, validação de lance, feedback em cp e verificação completa `Sync -> Analyze -> Fraquezas -> Recomendações -> Drills`.

---

## Marcos de Verificação
1. **Marco 1 (fim da Sprint 1):** `sync` importa partidas reais de `Drunk_Magnus77` e 2ª execução confirma `0` duplicatas.
2. **Marco 2 (fim da Sprint 2):** Stockfish analisa lote real sem bloquear o FastAPI (`/api/health` responsivo).
3. **Marco 3 (fim da Sprint 4):** `report` e `recommend` geram diagnóstico por fase e recomendações em 3 níveis coerentes.
4. **Marco 4 (fim da Sprint 5):** Fluxo ponta a ponta validado no navegador em `http://localhost:8080`.
