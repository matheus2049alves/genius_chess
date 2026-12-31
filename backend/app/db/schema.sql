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

CREATE INDEX IF NOT EXISTS idx_srs_ingame_credits_game_ply ON srs_ingame_credits (game_id, ply);
CREATE INDEX IF NOT EXISTS idx_srs_ingame_credits_at ON srs_ingame_credits (credited_at DESC);

-- Sprint 13: Cursos de aberturas, trilhas sequenciais e histórico de testes
CREATE TABLE IF NOT EXISTS repertoire_openings (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    slug              TEXT NOT NULL,
    side              TEXT NOT NULL CHECK (side IN ('white', 'black')),
    name              TEXT NOT NULL,
    eco               TEXT,
    style             TEXT NOT NULL DEFAULT 'Sólido',
    complexity        INTEGER NOT NULL DEFAULT 2 CHECK (complexity BETWEEN 1 AND 5),
    root_moves_uci    TEXT NOT NULL,
    short_description TEXT NOT NULL DEFAULT '',
    source            TEXT NOT NULL DEFAULT 'auto_detected'
                          CHECK (source IN ('auto_detected', 'catalog_added', 'custom')),
    catalog_id        INTEGER REFERENCES opening_catalog(id) ON DELETE SET NULL,
    is_archived       INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    structure_slug    TEXT,
    catalog_version   INTEGER NOT NULL DEFAULT 1,
    coverage_pct      REAL,
    covered_games     INTEGER NOT NULL DEFAULT 0,
    audited_games     INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (side, slug)
);

CREATE TABLE IF NOT EXISTS opening_trail_sections (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    opening_id          INTEGER NOT NULL REFERENCES repertoire_openings(id) ON DELETE CASCADE,
    order_index         INTEGER NOT NULL,
    title               TEXT NOT NULL,
    short_title         TEXT NOT NULL,
    objective           TEXT NOT NULL DEFAULT '',
    start_fen           TEXT NOT NULL,
    moves_uci_json      TEXT NOT NULL,
    step_notes_json     TEXT NOT NULL DEFAULT '{}',
    status              TEXT NOT NULL DEFAULT 'unlocked'
                            CHECK (status IN ('locked', 'unlocked', 'completed')),
    layer               TEXT NOT NULL DEFAULT 'trunk',
    branch_fen_key      TEXT,
    branch_trigger_uci  TEXT,
    contrast_note_json  TEXT NOT NULL DEFAULT '{}',
    mastery_state       TEXT NOT NULL DEFAULT 'unseen',
    critical_ply_offset INTEGER NOT NULL DEFAULT 0,
    chapter_source      TEXT NOT NULL DEFAULT 'curated',
    best_score          INTEGER,
    total_user_moves    INTEGER NOT NULL DEFAULT 0,
    attempts_count      INTEGER NOT NULL DEFAULT 0,
    unlocked_at         TEXT,
    completed_at        TEXT,
    last_tested_at      TEXT,
    UNIQUE (opening_id, order_index)
);

CREATE TABLE IF NOT EXISTS opening_section_tests (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    section_id               INTEGER NOT NULL REFERENCES opening_trail_sections(id) ON DELETE CASCADE,
    score                    INTEGER NOT NULL,
    total                    INTEGER NOT NULL,
    pass_threshold           INTEGER NOT NULL,
    passed                   INTEGER NOT NULL CHECK (passed IN (0, 1)),
    missed_moves_json        TEXT NOT NULL DEFAULT '[]',
    needs_relearn            INTEGER NOT NULL DEFAULT 0 CHECK (needs_relearn IN (0, 1)),
    repeated_missed_json     TEXT NOT NULL DEFAULT '[]',
    unlocked_next_section_id INTEGER REFERENCES opening_trail_sections(id) ON DELETE SET NULL,
    srs_review_item_id       INTEGER REFERENCES review_items(id) ON DELETE SET NULL,
    study_version            TEXT,
    created_at               TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_opening_trail_sections_opening
    ON opening_trail_sections (opening_id, order_index);
CREATE INDEX IF NOT EXISTS idx_opening_section_tests_section
    ON opening_section_tests (section_id, created_at DESC);

-- Registro diário de drills concluídos (persiste progresso da meta diária)
CREATE TABLE IF NOT EXISTS review_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    review_item_id INTEGER NOT NULL REFERENCES review_items(id) ON DELETE CASCADE,
    kind           TEXT NOT NULL,
    quality        INTEGER NOT NULL,
    correct        INTEGER NOT NULL CHECK (correct IN (0, 1)),
    reviewed_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    reviewed_date  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_review_logs_date ON review_logs (reviewed_date);

CREATE INDEX IF NOT EXISTS idx_review_logs_item ON review_logs (review_item_id, reviewed_at);
CREATE INDEX IF NOT EXISTS idx_opening_section_tests_srs ON opening_section_tests (srs_review_item_id);

CREATE TABLE IF NOT EXISTS review_presentations (
    id              TEXT PRIMARY KEY,
    session_id      TEXT NOT NULL,
    profile         TEXT NOT NULL,
    review_item_id  INTEGER NOT NULL REFERENCES review_items(id) ON DELETE CASCADE,
    origin          TEXT NOT NULL CHECK (origin IN ('daily', 'focus', 'extra')),
    rhythm          TEXT NOT NULL,
    time_class      TEXT,
    game_id         INTEGER,
    ply             INTEGER,
    ref_id          TEXT NOT NULL,
    version         TEXT NOT NULL,
    snapshot_json   TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    created_date    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_review_presentations_item ON review_presentations (review_item_id);
CREATE INDEX IF NOT EXISTS idx_review_presentations_session ON review_presentations
    (profile, session_id, rhythm, created_at DESC);

CREATE TABLE IF NOT EXISTS review_attempts (
    presentation_id TEXT NOT NULL REFERENCES review_presentations(id) ON DELETE CASCADE,
    sequence         INTEGER NOT NULL CHECK (sequence > 0),
    action           TEXT NOT NULL CHECK (action IN ('move', 'hint', 'reveal')),
    line_step        INTEGER NOT NULL,
    fen              TEXT NOT NULL,
    played_uci       TEXT,
    outcome          TEXT NOT NULL CHECK (outcome IN ('correct', 'incorrect', 'unavailable', 'hint', 'reveal')),
    alternative      INTEGER NOT NULL CHECK (alternative IN (0, 1)),
    feedback         TEXT NOT NULL,
    active_ms        INTEGER NOT NULL CHECK (active_ms >= 0),
    occurred_at      TEXT NOT NULL,
    occurred_date    TEXT NOT NULL,
    PRIMARY KEY (presentation_id, sequence)
);

CREATE TABLE IF NOT EXISTS review_completions (
    presentation_id TEXT PRIMARY KEY REFERENCES review_presentations(id) ON DELETE CASCADE,
    review_log_id   INTEGER NOT NULL UNIQUE REFERENCES review_logs(id) ON DELETE CASCADE,
    classification  TEXT NOT NULL CHECK (classification IN ('independent', 'assisted', 'corrected', 'revealed', 'unverified')),
    completed_at    TEXT NOT NULL,
    due_date        TEXT NOT NULL,
    result_json     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_ingame_encounters (
    review_item_id  INTEGER NOT NULL REFERENCES review_items(id) ON DELETE CASCADE,
    game_id         INTEGER REFERENCES games(id) ON DELETE SET NULL,
    source          TEXT NOT NULL,
    external_id     TEXT NOT NULL,
    ply             INTEGER NOT NULL,
    fen_key         TEXT NOT NULL,
    expected_uci    TEXT,
    played_uci      TEXT NOT NULL,
    started_at      TEXT,
    outcome         TEXT NOT NULL CHECK (outcome IN ('correct', 'incorrect', 'indeterminate')),
    awarded         INTEGER NOT NULL CHECK (awarded IN (0, 1)),
    observed_at     TEXT NOT NULL,
    PRIMARY KEY (review_item_id, source, external_id, ply)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_review_encounters_award
    ON review_ingame_encounters (source, external_id, ply) WHERE awarded = 1;

CREATE TABLE IF NOT EXISTS progress_cycles (
    id              TEXT PRIMARY KEY,
    profile         TEXT NOT NULL,
    rhythm          TEXT NOT NULL,
    time_control    TEXT NOT NULL,
    theme           TEXT NOT NULL,
    question        TEXT NOT NULL,
    metric_version  INTEGER NOT NULL,
    started_at      TEXT NOT NULL,
    baseline_json   TEXT NOT NULL,
    closed_at       TEXT,
    result_json     TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_progress_cycles_active
    ON progress_cycles (profile) WHERE closed_at IS NULL;

CREATE TABLE IF NOT EXISTS review_reply_predictions (
    presentation_id TEXT PRIMARY KEY REFERENCES review_presentations(id) ON DELETE CASCADE,
    fen             TEXT NOT NULL,
    predicted_uci   TEXT,
    comparison_json TEXT NOT NULL,
    occurred_at     TEXT NOT NULL
);
