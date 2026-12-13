-- Affiliate Intelligence & Profit System schema (MVP, local SQLite)
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT,
    name TEXT NOT NULL,
    category TEXT,
    platform TEXT,               -- tiktok / shopee / other
    product_url TEXT,
    shop_id TEXT,
    shop_name TEXT,
    price REAL,
    discount REAL DEFAULT 0,
    commission_rate REAL,        -- percent, e.g. 12.5
    commission_amount REAL,
    sales_volume INTEGER,
    rating REAL,
    review_count INTEGER,
    return_risk REAL,            -- 0..1
    competition_level REAL,      -- 0..1
    target_customer TEXT,
    pain_point TEXT,
    purchase_intent REAL,        -- 0..1
    content_opportunity REAL,    -- 0..1
    seller_trust REAL,           -- 0..1
    commission_stability REAL,   -- 0..1
    -- provenance
    source TEXT NOT NULL DEFAULT 'manual',
    source_url TEXT,
    collected_at TEXT NOT NULL,
    last_updated TEXT NOT NULL,
    data_status TEXT NOT NULL DEFAULT 'real',   -- real / mock / manual
    confidence REAL NOT NULL DEFAULT 0.5,
    permission_status TEXT DEFAULT 'unknown',
    notes TEXT
);

CREATE TABLE IF NOT EXISTS experiments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    channel TEXT,
    content_angle TEXT,
    clicks INTEGER DEFAULT 0,
    orders INTEGER DEFAULT 0,
    commission_earned REAL DEFAULT 0,
    hours_spent REAL DEFAULT 0,
    status TEXT DEFAULT 'running',   -- running / paused / done
    started_at TEXT NOT NULL,
    notes TEXT
);

-- Commission ledger: state machine with identity fields so the same commission
-- moving confirmed -> paid is never counted twice.
CREATE TABLE IF NOT EXISTS commission_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    experiment_id INTEGER REFERENCES experiments(id) ON DELETE CASCADE,
    commission_id TEXT,          -- provider commission id (dedupe key)
    order_id TEXT,
    transaction_id TEXT,
    state TEXT NOT NULL,     -- forecast / pending / confirmed / paid / cancelled / refunded / adjusted
    amount REAL NOT NULL,
    recorded_at TEXT NOT NULL,
    note TEXT
);

CREATE TABLE IF NOT EXISTS ai_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    created_at TEXT,
    updated_at TEXT,
    archived INTEGER NOT NULL DEFAULT 0,
    pinned INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ai_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    model TEXT,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    created_at TEXT,
    FOREIGN KEY(conversation_id) REFERENCES ai_conversations(id)
);

CREATE TABLE IF NOT EXISTS ai_request_ledger (
    key TEXT PRIMARY KEY,
    response TEXT NOT NULL,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS ai_task_runs (
    task_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    state TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    payload TEXT,
    result TEXT,
    error_class TEXT,
    error TEXT,
    generation_calls INTEGER DEFAULT 0,
    cancellation_requested INTEGER DEFAULT 0,
    transport_cancelled INTEGER DEFAULT 0,
    gateway_confirmed INTEGER DEFAULT 0,
    risk_note TEXT,
    reservation_id TEXT,
    started_at REAL,
    finished_at REAL,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS idx_ai_task_runs_request ON ai_task_runs(request_id);
CREATE INDEX IF NOT EXISTS idx_ai_task_runs_state ON ai_task_runs(state);

-- Persistent budget holds. A hold survives restart and is only released by
-- an explicit, authoritative settlement. task_id/request_id keep each hold
-- linked to the generation it protects.
CREATE TABLE IF NOT EXISTS ai_reservations (
    reservation_id TEXT PRIMARY KEY,
    task_id TEXT,
    request_id TEXT,
    estimated_cost REAL,          -- NULL = UNKNOWN, never treated as zero
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    uncertain INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    settled_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_ai_reservations_task ON ai_reservations(task_id);
CREATE INDEX IF NOT EXISTS idx_ai_reservations_request ON ai_reservations(request_id);
CREATE INDEX IF NOT EXISTS idx_ai_reservations_active ON ai_reservations(settled_at);

-- Full, non-truncated AI results saved by the user. localStorage is never a
-- result store: this table is the canonical append-only result ledger.
CREATE TABLE IF NOT EXISTS ai_saved_results (
    result_id TEXT PRIMARY KEY,
    conversation_id TEXT,
    task_id TEXT,
    request_id TEXT,
    product_id TEXT,
    research_id TEXT,
    content_id TEXT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT,
    evidence_json TEXT,
    scope_json TEXT,
    data_version TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_saved_results_conversation ON ai_saved_results(conversation_id);
CREATE INDEX IF NOT EXISTS idx_ai_saved_results_product ON ai_saved_results(product_id);

CREATE TABLE IF NOT EXISTS ai_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    ts_utc TEXT,
    ts_local TEXT,
    task_id TEXT,
    conversation_id TEXT,
    module TEXT,
    provider TEXT NOT NULL,
    model TEXT,
    protocol TEXT,
    request_id TEXT,
    payload_bytes INTEGER DEFAULT 0,
    max_tokens INTEGER DEFAULT 0,
    est_input_tokens INTEGER DEFAULT 0,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    cache_read_tokens INTEGER DEFAULT 0,
    cache_write_tokens INTEGER DEFAULT 0,
    stop_reason TEXT,
    status_code INTEGER,
    retry_count INTEGER DEFAULT 0,
    latency_ms INTEGER DEFAULT 0,
    estimated_cost REAL DEFAULT 0,
    provider_cost REAL DEFAULT -1,
    ok INTEGER DEFAULT 1,
    error TEXT,
    error_class TEXT,
    usage_mismatch INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS watchlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL,
    note TEXT,
    UNIQUE(product_id)
);

-- Persistent key/value settings (AI configuration, etc.)
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT NOT NULL
);

-- Price / sales history snapshots (per product, with provenance)
CREATE TABLE IF NOT EXISTS product_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    price REAL,
    sales_volume INTEGER,
    rating REAL,
    review_count INTEGER,
    source TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);

-- AI-generated analyses (consumer / content / muse / decision), with provenance
CREATE TABLE IF NOT EXISTS ai_analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,          -- consumer / content / muse / decision
    model TEXT,
    content TEXT NOT NULL,       -- JSON result
    evidence TEXT,               -- JSON: data used
    data_status TEXT NOT NULL DEFAULT 'ai_hypothesis',
    created_at TEXT NOT NULL
);

-- Content drafts produced from Content Intelligence
CREATE TABLE IF NOT EXISTS content_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    platform TEXT,
    angle TEXT,
    hook TEXT,
    script TEXT,
    caption TEXT,
    cta TEXT,
    title TEXT,
    keywords TEXT,
    hashtags TEXT,
    status TEXT DEFAULT 'draft',   -- draft / scheduled / posted
    created_at TEXT NOT NULL
);

-- Customer reviews (provenance kept, personal info stripped before storage)
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    rating REAL,
    review_text TEXT NOT NULL,
    source_url TEXT,
    collected_at TEXT NOT NULL,
    data_status TEXT NOT NULL DEFAULT 'manual',   -- real / manual / mock
    permission_status TEXT DEFAULT 'unknown'
);

-- Affiliate links the USER supplies (never generated)
CREATE TABLE IF NOT EXISTS affiliate_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    platform TEXT,
    url TEXT NOT NULL,
    label TEXT,
    created_at TEXT NOT NULL
);

-- Campaigns group content + links for one product push
CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    affiliate_link_id INTEGER REFERENCES affiliate_links(id) ON DELETE SET NULL,
    status TEXT DEFAULT 'active',   -- active / paused / done
    created_at TEXT NOT NULL,
    notes TEXT
);

-- Content calendar items + per-video performance
CREATE TABLE IF NOT EXISTS content_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    draft_id INTEGER REFERENCES content_drafts(id) ON DELETE SET NULL,
    platform TEXT,
    title TEXT,
    hook TEXT,
    script TEXT,
    cta TEXT,
    video_id TEXT,
    status TEXT DEFAULT 'idea',   -- idea/researching/draft/approved/generating/ready/published/measuring/archived
    publish_date TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_item_id INTEGER REFERENCES content_items(id) ON DELETE CASCADE,
    recorded_at TEXT NOT NULL,
    views INTEGER DEFAULT 0,
    impressions INTEGER DEFAULT 0,
    avg_watch_time REAL DEFAULT 0,
    completion_rate REAL DEFAULT 0,
    likes INTEGER DEFAULT 0,
    comments INTEGER DEFAULT 0,
    shares INTEGER DEFAULT 0,
    saves INTEGER DEFAULT 0,
    clicks INTEGER DEFAULT 0,
    orders INTEGER DEFAULT 0,
    confirmed_orders INTEGER DEFAULT 0,
    cancelled_orders INTEGER DEFAULT 0,
    commission REAL DEFAULT 0,
    cost_gemini REAL DEFAULT 0,
    cost_muse REAL DEFAULT 0,   -- LEGACY (Muse removed in Directive 014): migrated to cost_production
    cost_production REAL DEFAULT 0,
    hours_spent REAL DEFAULT 0
);

-- Manual cost events (the ONLY source of costs). Performance snapshots are
-- measurements, not cost rows: video costs become an event once, when entered.
CREATE TABLE IF NOT EXISTS cost_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    content_item_id INTEGER REFERENCES content_items(id) ON DELETE SET NULL,
    bucket TEXT NOT NULL,   -- gemini/sample_product/ads/content_production/other
    amount REAL NOT NULL,
    recorded_at TEXT NOT NULL,                                  -- when we logged it (UTC)
    incurred_at TEXT,                                           -- when the money was spent (UTC)
    currency TEXT NOT NULL DEFAULT 'VND',
    source TEXT NOT NULL DEFAULT 'manual',                      -- manual / video / import
    external_id TEXT,                                           -- avoid duplicate imports
    status TEXT NOT NULL DEFAULT 'confirmed',                   -- confirmed / unallocated
    note TEXT
);

-- Viral Intelligence: PUBLIC content references the user supplies (never scraped)
-- observed_* fields are what the user actually saw; hypotheses are AI only.
CREATE TABLE IF NOT EXISTS viral_references (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    platform TEXT,
    source_url TEXT,
    creator TEXT,
    observed_views INTEGER,
    observed_likes INTEGER,
    observed_comments INTEGER,
    observed_shares INTEGER,
    hook TEXT,
    structure TEXT,
    duration_sec INTEGER,
    content_angle TEXT,
    cta TEXT,
    notes TEXT,
    data_status TEXT NOT NULL DEFAULT 'manual',   -- manual / real
    collected_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Content versions: every edit is a NEW row; old content is never overwritten
CREATE TABLE IF NOT EXISTS content_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL REFERENCES content_drafts(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    hook TEXT,
    script TEXT,
    caption TEXT,
    cta TEXT,
    title TEXT,
    keywords TEXT,
    hashtags TEXT,
    ai_model TEXT,
    change_summary TEXT,
    status TEXT NOT NULL DEFAULT 'draft',   -- draft / approved / archived
    created_at TEXT NOT NULL,
    UNIQUE(draft_id, version)
);

-- Working time log (Directive 016). Profit per hour uses these DATED sessions,
-- scoped to the same period as revenue/costs. Legacy experiments.hours_spent is
-- preserved but treated as undated (excluded from period reports).
CREATE TABLE IF NOT EXISTS work_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    content_item_id INTEGER REFERENCES content_items(id) ON DELETE SET NULL,
    activity_type TEXT,          -- research / content / production / ops / other
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL
);

-- Audit trail for cost edits/deletes (financial rows are never silently lost)
CREATE TABLE IF NOT EXISTS cost_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cost_id INTEGER,
    action TEXT NOT NULL,       -- update / delete
    before_json TEXT,
    after_json TEXT,
    recorded_at TEXT NOT NULL
);

-- Milestone 5 — lightweight local task queue (no external broker).
CREATE TABLE IF NOT EXISTS agent_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'local',        -- local / network / ai
    status TEXT NOT NULL DEFAULT 'queued',     -- queued / running / paused / done / cancelled / failed
    priority INTEGER NOT NULL DEFAULT 0,
    depends_on TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 1,
    progress INTEGER NOT NULL DEFAULT 0,
    payload TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    -- Executor state (separate from the public job status above and from the
    -- per-step state stored as JSON in step_state).
    job_state TEXT NOT NULL DEFAULT 'queued',   -- queued / running / paused / queued_resume / queued_retry / cancelled / failed / completed
    executor TEXT,                             -- local executor that owns this job (local_steps)
    step_state TEXT,                           -- JSON {"steps": [...], "cursor": n}
    generation INTEGER NOT NULL DEFAULT 0,      -- bumped on every dispatch/pause/resume/retry/cancel
    attempt_token TEXT,                        -- token of the current attempt; stale callbacks are rejected
    checkpoint INTEGER NOT NULL DEFAULT 0,      -- index of the next pending step
    pause_requested INTEGER NOT NULL DEFAULT 0,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    error_class TEXT,
    heartbeat_at TEXT
);

CREATE TABLE IF NOT EXISTS agent_task_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    -- Step/attempt context for executor logs (nullable for legacy rows).
    step TEXT,
    attempt INTEGER,
    generation INTEGER
);

-- Daily Action Center task state (stable task_key across restarts)
CREATE TABLE IF NOT EXISTS action_tasks (
    task_key TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'open',   -- open / done / snoozed / skipped
    priority_override TEXT,
    deadline TEXT,
    updated_at TEXT NOT NULL
);

-- Operator decisions: what was recommended, and what actually happened
-- (Phase 8 §9 "theo dõi kết quả quyết định trước đó"). Measured results are
-- recorded LATER by the user or by a script - never auto-invented.
CREATE TABLE IF NOT EXISTS operator_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    reason TEXT,
    evidence_json TEXT,
    confidence TEXT,
    expected_impact TEXT,
    risk TEXT,
    next_step TEXT,
    stop_criteria TEXT,
    source TEXT NOT NULL DEFAULT 'operator',   -- operator / user
    status TEXT NOT NULL DEFAULT 'open',       -- open / in_progress / done / dropped
    measured_result TEXT,
    measured_at TEXT,
    created_at TEXT NOT NULL
);

-- Production checklist per content item (Directive 017 Phase 6/9)
CREATE TABLE IF NOT EXISTS production_checklist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_item_id INTEGER NOT NULL REFERENCES content_items(id) ON DELETE CASCADE,
    step TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    done_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(content_item_id, step)
);

-- Content assets: user-supplied references only (never scraped/uploaded media)
CREATE TABLE IF NOT EXISTS content_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_item_id INTEGER REFERENCES content_items(id) ON DELETE CASCADE,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    kind TEXT NOT NULL DEFAULT 'reference',  -- reference / script_file / image_ref / video_ref / note
    label TEXT NOT NULL,
    url TEXT,
    note TEXT,
    created_at TEXT NOT NULL
);

-- Extension pairing: short-lived one-time codes (never stored in plaintext)
CREATE TABLE IF NOT EXISTS extension_pairing_codes (
    code_hash TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    origin TEXT
);

-- P1 Database Performance: read-path indexes (Directive 018).
-- Additive and idempotent; existing databases get them on next startup.
CREATE INDEX IF NOT EXISTS idx_products_platform ON products(platform);
CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);
CREATE INDEX IF NOT EXISTS idx_products_updated ON products(last_updated);
CREATE INDEX IF NOT EXISTS idx_product_history_product ON product_history(product_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_reviews_product ON reviews(product_id, id);
CREATE INDEX IF NOT EXISTS idx_ai_analyses_product ON ai_analyses(product_id, id);
CREATE INDEX IF NOT EXISTS idx_ai_messages_conversation ON ai_messages(conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_content_items_product ON content_items(product_id);
CREATE INDEX IF NOT EXISTS idx_content_items_status ON content_items(status);
CREATE INDEX IF NOT EXISTS idx_content_performance_item ON content_performance(content_item_id, id);
CREATE INDEX IF NOT EXISTS idx_cost_entries_product ON cost_entries(product_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_campaigns_product ON campaigns(product_id);
CREATE INDEX IF NOT EXISTS idx_experiments_product ON experiments(product_id);
CREATE INDEX IF NOT EXISTS idx_viral_references_product ON viral_references(product_id, collected_at);
CREATE INDEX IF NOT EXISTS idx_work_sessions_product ON work_sessions(product_id, started_at);
CREATE INDEX IF NOT EXISTS idx_affiliate_links_product ON affiliate_links(product_id);
CREATE INDEX IF NOT EXISTS idx_ai_saved_results_created ON ai_saved_results(created_at);

-- Data-version counters: one row per scope ('products', ...). Triggers bump
-- them inside the same transaction as the data change, so a scoring cache
-- keyed by (scope, version) is invalidated exactly when data changes.
CREATE TABLE IF NOT EXISTS data_versions (
    scope TEXT PRIMARY KEY,
    version INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
INSERT OR IGNORE INTO data_versions (scope, version, updated_at)
    VALUES ('products', 0, strftime('%Y-%m-%dT%H:%M:%SZ','now'));
CREATE TRIGGER IF NOT EXISTS trg_products_version_ins AFTER INSERT ON products
BEGIN
    UPDATE data_versions SET version = version + 1,
        updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE scope = 'products';
END;
CREATE TRIGGER IF NOT EXISTS trg_products_version_upd AFTER UPDATE ON products
BEGIN
    UPDATE data_versions SET version = version + 1,
        updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE scope = 'products';
END;
CREATE TRIGGER IF NOT EXISTS trg_products_version_del AFTER DELETE ON products
BEGIN
    UPDATE data_versions SET version = version + 1,
        updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE scope = 'products';
END;
