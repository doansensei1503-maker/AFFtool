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

CREATE TABLE IF NOT EXISTS commission_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    experiment_id INTEGER REFERENCES experiments(id) ON DELETE CASCADE,
    state TEXT NOT NULL,     -- forecast / pending / confirmed / paid
    amount REAL NOT NULL,
    recorded_at TEXT NOT NULL,
    note TEXT
);

CREATE TABLE IF NOT EXISTS ai_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    estimated_cost REAL DEFAULT 0,
    ok INTEGER DEFAULT 1,
    error TEXT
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
