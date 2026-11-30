-- The Hunting Board (app/hunts.py): customers who switch on "Share my live hunt" in the app get a live card in the Discord channel #current-grinds
-- while they farm. One row per customer while a hunt is live; deleted when the hunt ends (the card is taken down, an optional recap is posted).
-- payload holds ONLY the fields the customer chose to share (the app filters before sending; the server validates every field).
CREATE TABLE live_hunts (
    customer_id   UUID PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
    session_key   TEXT NOT NULL,                    -- the app's session id: a new value = the previous hunt ended
    started_at    TIMESTAMPTZ NOT NULL,
    last_beat_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload       JSONB NOT NULL,
    show_as       TEXT NOT NULL DEFAULT 'anon',     -- discord | anon
    recap         BOOLEAN NOT NULL DEFAULT false,
    paused        BOOLEAN NOT NULL DEFAULT false,
    momentum      TEXT NOT NULL DEFAULT 'steady',   -- rising | steady | falling (recent pace vs the hunt's average)
    sample        JSONB,                            -- the previous {t, total} pace sample
    spark         JSONB,                            -- the pace chart: [[active seconds, EXP/h or mesos/h], ...], one point a minute
    message_id    TEXT,                             -- the live card in #current-grinds
    rendered_at   TIMESTAMPTZ
);

CREATE TABLE hunt_board (
    id           INTEGER PRIMARY KEY CHECK (id = 1),
    message_id   TEXT,
    rendered_at  TIMESTAMPTZ
);
