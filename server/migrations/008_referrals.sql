-- Referrals (app/referrals.py). Every customer can have one code; a referral links a friend (referee) to the customer who invited them (referrer).
-- The referrer is only rewarded once the friend has really paid and stayed (see referrals.evaluate); every state change is kept here.

CREATE TABLE IF NOT EXISTS referral_codes (
    customer_id  UUID PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
    code         TEXT NOT NULL UNIQUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS referrals (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    referrer_id    UUID NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    referee_id     UUID NOT NULL UNIQUE REFERENCES customers(id) ON DELETE CASCADE,    -- one referrer per friend, ever
    code           TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending',     -- pending (signed up) | paid (friend paid, in the hold) | granted | clawed_back | void | expired
    void_reason    TEXT,
    flagged        TEXT,                                 -- why a human must look before any reward (NULL = fine)
    approved       BOOLEAN NOT NULL DEFAULT false,       -- a human cleared the flag
    signup_ip      TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    paid_at        TIMESTAMPTZ,                          -- the friend's first payment above $0
    granted_at     TIMESTAMPTZ,
    clawback_until TIMESTAMPTZ,                          -- a refund / dispute / cancellation before this takes the reward back
    clawed_back_at TIMESTAMPTZ,
    credit_cents   INTEGER,
    credit_txn     TEXT,                                 -- Stripe customer-balance transaction that gave the referrer their month
    clawback_txn   TEXT
);
CREATE INDEX IF NOT EXISTS idx_referrals_referrer ON referrals(referrer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_referrals_status ON referrals(status);

-- A referred friend's longer trial (NULL = the normal TRIAL_DAYS).
ALTER TABLE trials ADD COLUMN IF NOT EXISTS days INTEGER;
