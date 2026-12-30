-- CivicPulse PostgreSQL 15+ Production Parity Schema
-- Version: 001_initial
-- Owner: Agent 9 (Database Engineer)
-- Notes: Optional PostGIS extension can replace (latitude, longitude) B-tree index with geography(Point, 4326) GiST.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS departments (
    id BIGSERIAL PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    sla_hours_default INTEGER NOT NULL DEFAULT 72 CHECK (sla_hours_default > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('citizen', 'staff', 'admin')),
    password_hash TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    department_id BIGINT REFERENCES departments(id) ON DELETE SET NULL,
    job_title TEXT NOT NULL DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    avatar_initials TEXT NOT NULL DEFAULT '',
    last_login_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sessions (
    id BIGSERIAL PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    csrf_token TEXT NOT NULL,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ip_address TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT '',
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS incidents (
    id BIGSERIAL PRIMARY KEY,
    tracking_code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL CHECK (char_length(title) BETWEEN 4 AND 160),
    description TEXT NOT NULL CHECK (char_length(description) BETWEEN 10 AND 4000),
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
    reporter_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    assigned_to_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    department_id BIGINT REFERENCES departments(id) ON DELETE SET NULL,
    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN -90.0 AND 90.0),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180.0 AND 180.0),
    address TEXT NOT NULL DEFAULT '',
    district TEXT NOT NULL DEFAULT 'Central',
    due_date TIMESTAMPTZ,
    ai_provider TEXT NOT NULL DEFAULT 'none',
    ai_confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (ai_confidence BETWEEN 0.0 AND 1.0),
    ai_suggested_category TEXT,
    ai_suggested_severity TEXT,
    ai_explanation JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_analyzed_at TIMESTAMPTZ,
    duplicate_of_id BIGINT REFERENCES incidents(id) ON DELETE SET NULL,
    verified_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    verified_at TIMESTAMPTZ,
    resolution_note TEXT NOT NULL DEFAULT '',
    resolved_at TIMESTAMPTZ,
    is_public BOOLEAN NOT NULL DEFAULT TRUE,
    upvote_count INTEGER NOT NULL DEFAULT 0 CHECK (upvote_count >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS incident_photos (
    id BIGSERIAL PRIMARY KEY,
    incident_id BIGINT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    photo_type TEXT NOT NULL DEFAULT 'report' CHECK (photo_type IN ('report', 'progress', 'completion')),
    storage_key TEXT NOT NULL UNIQUE,
    original_name TEXT NOT NULL,
    mime_type TEXT NOT NULL CHECK (mime_type IN ('image/jpeg', 'image/png', 'image/webp', 'image/gif')),
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 10485760),
    sha256_hash TEXT NOT NULL,
    perceptual_hash TEXT NOT NULL DEFAULT '',
    width INTEGER,
    height INTEGER,
    uploaded_by_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS incident_comments (
    id BIGSERIAL PRIMARY KEY,
    incident_id BIGINT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    author_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    body TEXT NOT NULL CHECK (char_length(body) BETWEEN 1 AND 2000),
    is_internal BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS status_history (
    id BIGSERIAL PRIMARY KEY,
    incident_id BIGINT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    from_status TEXT,
    to_status TEXT NOT NULL,
    changed_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS duplicate_flags (
    id BIGSERIAL PRIMARY KEY,
    incident_id BIGINT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    candidate_incident_id BIGINT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    similarity_score DOUBLE PRECISION NOT NULL CHECK (similarity_score BETWEEN 0.0 AND 1.0),
    distance_meters DOUBLE PRECISION NOT NULL CHECK (distance_meters >= 0.0),
    text_similarity DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    image_similarity DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    reasons_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'dismissed')),
    reviewed_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(incident_id, candidate_incident_id),
    CHECK(incident_id <> candidate_incident_id)
);

CREATE TABLE IF NOT EXISTS incident_upvotes (
    incident_id BIGINT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (incident_id, user_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    incident_id BIGINT REFERENCES incidents(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    actor_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_email_lower ON users(lower(email));
CREATE INDEX IF NOT EXISTS idx_incidents_status_priority ON incidents(status, priority_score DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_category_status ON incidents(category, status);
CREATE INDEX IF NOT EXISTS idx_incidents_reporter ON incidents(reporter_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_assigned ON incidents(assigned_to_id, status, priority_score DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_geo ON incidents(latitude, longitude);
CREATE INDEX IF NOT EXISTS idx_incidents_ai_explanation_gin ON incidents USING gin(ai_explanation);
CREATE INDEX IF NOT EXISTS idx_notifications_user_unread ON notifications(user_id, is_read, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at DESC);
