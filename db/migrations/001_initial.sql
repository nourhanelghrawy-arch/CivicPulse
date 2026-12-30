-- CivicPulse SQLite 3.49+ Initial Schema Migration
-- Version: 001_initial
-- Owner: Agent 9 (Database Engineer)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    sla_hours_default INTEGER NOT NULL DEFAULT 72 CHECK (sla_hours_default > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('citizen', 'staff', 'admin')),
    password_hash TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    job_title TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    avatar_initials TEXT NOT NULL DEFAULT '',
    last_login_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    csrf_token TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ip_address TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT '',
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tracking_code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL CHECK (length(title) >= 4 AND length(title) <= 160),
    description TEXT NOT NULL CHECK (length(description) >= 10 AND length(description) <= 4000),
    category TEXT NOT NULL CHECK (category IN (
        'pothole', 'streetlight', 'water_leak', 'waste_dumping',
        'sidewalk_damage', 'traffic_signal', 'drainage', 'graffiti',
        'tree_hazard', 'park_facility', 'other'
    )),
    status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN (
        'submitted', 'triaged', 'assigned', 'in_progress',
        'pending_verification', 'resolved', 'duplicate', 'rejected', 'reopened'
    )),
    severity TEXT NOT NULL DEFAULT 'medium' CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    urgency_score INTEGER NOT NULL DEFAULT 50 CHECK (urgency_score BETWEEN 0 AND 100),
    priority_score INTEGER NOT NULL DEFAULT 50 CHECK (priority_score BETWEEN 0 AND 100),
    reporter_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    assigned_to_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    latitude REAL NOT NULL CHECK (latitude BETWEEN -90.0 AND 90.0),
    longitude REAL NOT NULL CHECK (longitude BETWEEN -180.0 AND 180.0),
    address TEXT NOT NULL DEFAULT '',
    district TEXT NOT NULL DEFAULT 'Central',
    due_date TEXT,
    ai_provider TEXT NOT NULL DEFAULT 'none',
    ai_confidence REAL NOT NULL DEFAULT 0.0 CHECK (ai_confidence BETWEEN 0.0 AND 1.0),
    ai_suggested_category TEXT,
    ai_suggested_severity TEXT,
    ai_explanation TEXT NOT NULL DEFAULT '[]',
    ai_analyzed_at TEXT,
    duplicate_of_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    verified_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    verified_at TEXT,
    resolution_note TEXT NOT NULL DEFAULT '',
    resolved_at TEXT,
    is_public INTEGER NOT NULL DEFAULT 1 CHECK (is_public IN (0, 1)),
    upvote_count INTEGER NOT NULL DEFAULT 0 CHECK (upvote_count >= 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS incident_photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    photo_type TEXT NOT NULL DEFAULT 'report' CHECK (photo_type IN ('report', 'progress', 'completion')),
    storage_key TEXT NOT NULL UNIQUE,
    original_name TEXT NOT NULL,
    mime_type TEXT NOT NULL CHECK (mime_type IN ('image/jpeg', 'image/png', 'image/webp', 'image/gif')),
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 10485760),
    sha256_hash TEXT NOT NULL,
    perceptual_hash TEXT NOT NULL DEFAULT '',
    width INTEGER,
    height INTEGER,
    uploaded_by_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS incident_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    author_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    body TEXT NOT NULL CHECK (length(body) >= 1 AND length(body) <= 2000),
    is_internal INTEGER NOT NULL DEFAULT 0 CHECK (is_internal IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    from_status TEXT,
    to_status TEXT NOT NULL,
    changed_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS duplicate_flags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    candidate_incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    similarity_score REAL NOT NULL CHECK (similarity_score BETWEEN 0.0 AND 1.0),
    distance_meters REAL NOT NULL CHECK (distance_meters >= 0.0),
    text_similarity REAL NOT NULL DEFAULT 0.0,
    image_similarity REAL NOT NULL DEFAULT 0.0,
    reasons_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'dismissed')),
    reviewed_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(incident_id, candidate_incident_id),
    CHECK(incident_id != candidate_incident_id)
);

CREATE TABLE IF NOT EXISTS incident_upvotes (
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (incident_id, user_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Indexes for high-frequency queries, dashboards, map bounding boxes, and duplicate checks
CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role, is_active);
CREATE INDEX IF NOT EXISTS idx_sessions_user_expires ON sessions(user_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_incidents_status_priority ON incidents(status, priority_score DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_category_status ON incidents(category, status);
CREATE INDEX IF NOT EXISTS idx_incidents_reporter ON incidents(reporter_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_assigned ON incidents(assigned_to_id, status, priority_score DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_geo ON incidents(latitude, longitude);
CREATE INDEX IF NOT EXISTS idx_incidents_district_created ON incidents(district, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_public_created ON incidents(is_public, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_due_date ON incidents(due_date) WHERE due_date IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_photos_incident_type ON incident_photos(incident_id, photo_type);
CREATE INDEX IF NOT EXISTS idx_comments_incident ON incident_comments(incident_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_history_incident ON status_history(incident_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_dup_flags_status ON duplicate_flags(status, similarity_score DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_user_unread ON notifications(user_id, is_read, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at DESC);

-- Triggers to keep updated_at consistent
CREATE TRIGGER IF NOT EXISTS trg_users_updated_at
AFTER UPDATE ON users
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE users SET updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_incidents_updated_at
AFTER UPDATE ON incidents
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE incidents SET updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id;
END;
