-- Browser tracker (app/web.py). One live browser connection per licence, and the reader files the browser downloads after logging in.
-- The files live here, not in git: this repository is public and they are not. Upload with scripts/publish_web.py.
CREATE TABLE IF NOT EXISTS web_sessions (
    license_id  UUID PRIMARY KEY REFERENCES licenses(id) ON DELETE CASCADE,   -- primary key = at most one per licence
    session_id  TEXT NOT NULL,
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS web_files (
    name        TEXT PRIMARY KEY,
    content     BYTEA NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
