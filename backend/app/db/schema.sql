-- Lotus Local Trainer — Esquema Inicial SQLite (MVP)
-- Referência: CONTEXT.md (Seção 6) & docs/adr/0001-local-stack-and-database-schema.md

CREATE TABLE IF NOT EXISTS games (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source          TEXT NOT NULL,
    external_id     TEXT NOT NULL,
    pgn_raw         TEXT NOT NULL,
    white           TEXT NOT NULL,
    black           TEXT NOT NULL,
    user_color      TEXT NOT NULL CHECK (user_color IN ('white', 'black')),
    time_class      TEXT NOT NULL,
    result          TEXT NOT NULL,
    eco             TEXT,
    opening_name    TEXT,
    played_at       TEXT NOT NULL,
    analysis_status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (analysis_status IN ('pending', 'running', 'done', 'error')),
    analyzed_at     TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (source, external_id)
);

CREATE TABLE IF NOT EXISTS game_moves (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id        INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply            INTEGER NOT NULL,
    phase          TEXT NOT NULL CHECK (phase IN ('opening', 'middlegame', 'endgame')),
    fen_before     TEXT NOT NULL,
    played_uci     TEXT NOT NULL,
    best_uci       TEXT,
    eval_before_cp INTEGER,
    eval_after_cp  INTEGER,
    cp_loss        INTEGER,
    is_user_move   INTEGER NOT NULL CHECK (is_user_move IN (0, 1)),
    UNIQUE (game_id, ply)
);

CREATE TABLE IF NOT EXISTS positions (
    fen_key       TEXT PRIMARY KEY,
    eco           TEXT,
    move_san      TEXT,
    eval_cp       INTEGER,
    mate_in       INTEGER,
    best_move_uci TEXT,
    pv_uci        TEXT,
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS repertoire_lines (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    side           TEXT NOT NULL CHECK (side IN ('white', 'black')),
    name           TEXT NOT NULL,
    root_fen       TEXT NOT NULL,
    moves_uci_json TEXT NOT NULL,
    notes          TEXT,
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS review_items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL CHECK (kind IN ('opening_line', 'tactic', 'game_blunder', 'endgame')),
    ref_id        TEXT NOT NULL,
    ease          REAL NOT NULL DEFAULT 2.5,
    interval_days INTEGER NOT NULL DEFAULT 1,
    due_at        TEXT NOT NULL,
    streak        INTEGER NOT NULL DEFAULT 0,
    UNIQUE (kind, ref_id)
);

CREATE TABLE IF NOT EXISTS opening_catalog (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    eco             TEXT NOT NULL,
    name            TEXT NOT NULL,
    side            TEXT NOT NULL CHECK (side IN ('white', 'black')),
    root_moves_uci  TEXT NOT NULL,
    fen_key         TEXT NOT NULL,
    style_tags_json TEXT NOT NULL,
    complexity      TEXT NOT NULL CHECK (complexity IN ('low', 'medium', 'high')),
    short_plan      TEXT NOT NULL,
    UNIQUE (side, root_moves_uci)
);

CREATE TABLE IF NOT EXISTS weakness_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    period          TEXT NOT NULL,
    phase           TEXT NOT NULL CHECK (phase IN ('opening', 'middlegame', 'endgame')),
    eco             TEXT,
    side            TEXT NOT NULL CHECK (side IN ('white', 'black', 'both')),
    games_count     INTEGER NOT NULL,
    avg_cp_loss     REAL,
    blunder_rate    REAL,
    conversion_rate REAL,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Índices para consultas frequentes de análise, relatórios e drills
CREATE INDEX IF NOT EXISTS idx_games_played_at ON games (played_at DESC);
CREATE INDEX IF NOT EXISTS idx_games_eco_color ON games (eco, user_color);
CREATE INDEX IF NOT EXISTS idx_games_time_status ON games (time_class, analysis_status);
CREATE INDEX IF NOT EXISTS idx_game_moves_game_phase ON game_moves (game_id, phase);
CREATE INDEX IF NOT EXISTS idx_game_moves_fen_before ON game_moves (fen_before);
CREATE INDEX IF NOT EXISTS idx_review_items_due_at ON review_items (due_at);
CREATE INDEX IF NOT EXISTS idx_opening_catalog_fen_key ON opening_catalog (fen_key);

-- Sprint 9: Cache local do Lichess Opening Explorer e detecção de desvio de teoria
CREATE TABLE IF NOT EXISTS explorer_cache (
    fen_key      TEXT NOT NULL,
    source       TEXT NOT NULL DEFAULT 'lichess',
    rating_band  TEXT NOT NULL,
    speeds       TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    fetched_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (fen_key, source, rating_band, speeds)
);

CREATE INDEX IF NOT EXISTS idx_explorer_cache_fetched_at ON explorer_cache (fetched_at);

CREATE TABLE IF NOT EXISTS game_opening_deviations (
    game_id                 INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
    user_deviation_ply      INTEGER,
    user_deviation_fen_key  TEXT,
    user_deviation_uci      TEXT,
    user_deviation_san      TEXT,
    user_deviation_is_error INTEGER NOT NULL DEFAULT 0 CHECK (user_deviation_is_error IN (0, 1)),
    user_deviation_wp_loss  REAL,
    opp_deviation_ply       INTEGER,
    opp_deviation_fen_key   TEXT,
    opp_deviation_uci       TEXT,
    opp_deviation_san       TEXT,
    book_source             TEXT NOT NULL DEFAULT 'local',
    rating_band             TEXT,
    top_book_moves_json     TEXT,
    computed_at             TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Sprint 10: Crushing lines ("golpes") a partir de erros frequentes dos oponentes
CREATE TABLE IF NOT EXISTS crushing_lines (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    side                 TEXT NOT NULL CHECK (side IN ('white', 'black')),
    eco                  TEXT,
    opening_name         TEXT,
    trigger_fen_key      TEXT NOT NULL,
    trigger_fen          TEXT NOT NULL,
    opp_blunder_uci      TEXT NOT NULL,
    opp_blunder_san      TEXT NOT NULL,
    opp_freq_pct         REAL,
    opp_sample_count     INTEGER NOT NULL DEFAULT 1,
    source               TEXT NOT NULL CHECK (source IN ('user_games', 'lichess_explorer', 'hybrid')),
    rating_band          TEXT,
    line_uci_json        TEXT NOT NULL,
    line_san_json        TEXT NOT NULL,
    alt_defenses_json    TEXT NOT NULL DEFAULT '[]',
    eval_gain_cp         INTEGER NOT NULL,
    win_pct_gain         REAL NOT NULL,
    practical_win_pct    REAL,
    short_explanation    TEXT NOT NULL,
    sample_game_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (side, trigger_fen_key, opp_blunder_uci)
);

CREATE INDEX IF NOT EXISTS idx_crushing_lines_side_gain ON crushing_lines (side, win_pct_gain DESC);

-- Sprint 11: Crédito automático no SRS ao acertar posição revisada em partida real
CREATE TABLE IF NOT EXISTS srs_ingame_credits (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    review_item_id INTEGER NOT NULL REFERENCES review_items(id) ON DELETE CASCADE,
    game_id        INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply            INTEGER NOT NULL,
    fen_key        TEXT NOT NULL,
    played_uci     TEXT NOT NULL,
    credited_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (review_item_id, game_id, ply)
);

CREATE INDEX IF NOT EXISTS idx_srs_ingame_credits_at ON srs_ingame_credits (credited_at DESC);
