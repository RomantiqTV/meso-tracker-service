-- The rare loot log and the monster collection leaderboard (app/loot.py). Only customers with a linked Discord account ever have rows here, and switching
-- the feature off in the app deletes them. The Hunting Board tables (005) are left in place: nothing reads them any more.
CREATE TABLE loot_species (
    customer_id  UUID NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    species      TEXT NOT NULL,
    first_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    kills        BIGINT NOT NULL DEFAULT 0,
    kills_at     TIMESTAMPTZ NOT NULL DEFAULT now(),       -- ties on the per-monster board go to whoever got there first
    PRIMARY KEY (customer_id, species)
);

-- The last batch of kill counts taken from each customer: a resent batch is not counted twice.
CREATE TABLE loot_batches (
    customer_id  UUID PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
    batch        TEXT NOT NULL
);

-- One row per leaderboard message: 1 = the monster collection, 2 upwards = the pages of top killers per monster.
CREATE TABLE loot_board (
    id           INTEGER PRIMARY KEY,
    message_id   TEXT,
    digest       TEXT
);
