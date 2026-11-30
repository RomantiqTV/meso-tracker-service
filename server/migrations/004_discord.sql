-- Optional Discord link (app/discord_link.py): one Discord account per customer, used only to give the Subscriber role in the Meso Tracker
-- Discord server and take it away again when the subscription ends. No Discord tokens are kept: only the user id and the name to show in the app.
CREATE TABLE discord_links (
    customer_id       UUID PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
    discord_user_id   TEXT UNIQUE NOT NULL,
    discord_username  TEXT NOT NULL,
    linked_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    role_state        TEXT NOT NULL DEFAULT 'none',      -- what Discord was last told: none | subscriber | trial | absent (not in the server)
    synced_at         TIMESTAMPTZ
);
