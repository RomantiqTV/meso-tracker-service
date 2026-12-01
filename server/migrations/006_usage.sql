-- Usage tracking (app/usage.py): who used the app each day, how many separate runs (logins), and which version.
-- Days are UTC. No IPs are stored in the clear: app opens are grouped by an HMAC of the IP.
ALTER TABLE customers ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS last_seen_version TEXT;

CREATE TABLE IF NOT EXISTS usage_daily (
    day          DATE NOT NULL,
    customer_id  UUID NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    logins       INT NOT NULL DEFAULT 0,      -- separate runs of the app that started this day (seen again after a 75+ minute silence)
    checks       INT NOT NULL DEFAULT 0,      -- every authenticated call counted (licence checks, price list fetches)
    app_version  TEXT,                        -- the version the app last reported this day (licence checks carry it)
    first_at     TIMESTAMPTZ NOT NULL,
    last_at      TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (day, customer_id)
);

CREATE TABLE IF NOT EXISTS app_opens_daily (
    day      DATE NOT NULL,
    ip_hash  TEXT NOT NULL,                   -- HMAC(pepper, ip), first 16 hex chars
    opens    INT NOT NULL DEFAULT 0,          -- GET /v1/version: every launch, logged in or not
    PRIMARY KEY (day, ip_hash)
);
