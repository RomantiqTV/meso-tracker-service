"""All configuration comes from environment variables (set in Render's dashboard, never committed to git). Nothing here is a secret
value - it's just where each secret is read FROM. See ../../SETUP.md for where each one comes from and how to generate it."""
import os
import secrets


def _require(name, default=None):
    v = os.environ.get(name, default)
    if v is None:
        raise RuntimeError(f"Missing required environment variable: {name} (see SETUP.md)")
    return v


class Settings:
    def __init__(self):
        # Database (Render provides DATABASE_URL automatically when the web service is linked to a Render Postgres instance)
        self.database_url = _require("DATABASE_URL")

        # Stripe (dashboard.stripe.com -> Developers -> API keys / Webhooks)
        self.stripe_secret_key = _require("STRIPE_SECRET_KEY")
        self.stripe_webhook_secret = _require("STRIPE_WEBHOOK_SECRET")
        self.stripe_price_id = _require("STRIPE_PRICE_ID")          # the recurring $1.99/mo Price ID
        # Longer-term plans (see SETUP.md "Adding a plan") - optional: a plan whose Price ID isn't set yet is just
        # left out of checkout (see billing.price_id_for) rather than failing the whole server to start.
        self.stripe_price_id_6mo = os.environ.get("STRIPE_PRICE_ID_6MO", "")       # $8 every 6 months
        self.stripe_price_id_yearly = os.environ.get("STRIPE_PRICE_ID_YEARLY", "")  # $10/year
        self.stripe_publishable_key = os.environ.get("STRIPE_PUBLISHABLE_KEY", "")

        # Resend (resend.com -> API Keys) - transactional email: license key + download link after purchase
        self.resend_api_key = _require("RESEND_API_KEY")
        self.email_from = os.environ.get("EMAIL_FROM", "Meso Tracker <onboarding@resend.dev>")

        # Session tokens the app caches after a successful login (HS256 JWT, server-only secret - the client never needs this key)
        self.jwt_secret = _require("JWT_SIGNING_SECRET")
        self.session_ttl_hours = int(os.environ.get("SESSION_TTL_HOURS", "24"))
        self.offline_grace_hours = int(os.environ.get("OFFLINE_GRACE_HOURS", "72"))

        # A pepper mixed into the license-key hash (separate from jwt_secret, so rotating one doesn't invalidate the other)
        self.key_pepper = _require("LICENSE_KEY_PEPPER")

        # Where the website's Buy button sends people after Stripe Checkout, and where the app download lives
        self.site_url = os.environ.get("SITE_URL", "http://localhost:8000")
        self.download_url = os.environ.get("DOWNLOAD_URL", "")       # set once you have a Release asset URL (see SETUP.md)
        # The Microsoft Store page (https://apps.microsoft.com/detail/<product id>). Blank = the welcome email offers only the direct installer;
        # set it once the Store listing is live and the email shows both ways to install.
        self.store_url = os.environ.get("STORE_URL", "")

        # Auto-update advisory: edit these three env vars in Render whenever you ship a new build - no redeploy needed,
        # every client sees it on its next phone-home. Leave LATEST_VERSION blank to disable the update check entirely.
        self.latest_version = os.environ.get("LATEST_VERSION", "")
        self.min_supported_version = os.environ.get("MIN_SUPPORTED_VERSION", "")   # clients older than this are refused (426)
        self.release_notes = os.environ.get("RELEASE_NOTES", "")

        # How many devices one license may be active on at once (self-serve deactivate frees a slot - see /v1/deactivate)
        self.max_activations = int(os.environ.get("MAX_ACTIVATIONS", "1"))

        # Free trial without a card (trials.py): TRIAL_DAYS starts at the first time the app is opened; TRIAL_ENABLED=0 switches sign-ups off; at most TRIAL_PER_IP_PER_DAY sign-ups per IP per day.
        self.trial_days = int(os.environ.get("TRIAL_DAYS", "5"))
        self.trial_enabled = os.environ.get("TRIAL_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off", "")
        self.trial_per_ip_per_day = int(os.environ.get("TRIAL_PER_IP_PER_DAY", "3"))

        # Shared secret for the one-off /v1/admin/* endpoints (see main.py). Blank disables them entirely - set this
        # in Render only for the duration of a specific admin task, then clear it again.
        self.admin_key = os.environ.get("ADMIN_KEY", "")

        # The key the operator's hourly price push sends (X-Push-Key, POST /v1/admin/prices). Separate from ADMIN_KEY so the standing push does not
        # leave the one-off admin tools switched on. Blank disables the push endpoint (and GET /v1/prices answers 503 until a list exists).
        self.prices_push_key = os.environ.get("PRICES_PUSH_KEY", "")

        # Optional Discord link (discord_link.py): gives linked customers the Subscriber role in the Meso Tracker Discord server.
        # All of the first six must be set or the feature is off (the app's "Connect Discord" then says it isn't available); licences never depend on it.
        self.discord_client_id = os.environ.get("DISCORD_CLIENT_ID", "")            # Developer Portal > the app > OAuth2 > Client ID
        self.discord_client_secret = os.environ.get("DISCORD_CLIENT_SECRET", "")    # same page > Client Secret (secret)
        self.discord_bot_token = os.environ.get("DISCORD_BOT_TOKEN", "")            # same app > Bot > token (secret)
        self.discord_guild_id = os.environ.get("DISCORD_GUILD_ID", "")
        self.discord_subscriber_role_id = os.environ.get("DISCORD_SUBSCRIBER_ROLE_ID", "")
        self.discord_redirect_uri = os.environ.get("DISCORD_REDIRECT_URI", "")      # https://<this api>/v1/discord/callback, also listed under OAuth2 > Redirects
        self.discord_trial_role_id = os.environ.get("DISCORD_TRIAL_ROLE_ID", "")    # optional: a role for live free trials
        self.discord_invite_url = os.environ.get("DISCORD_INVITE_URL", "")          # optional: shown on the "linked" page

        # Discord blocks shared hosting IPs from time to time (Cloudflare). DISCORD_API_BASE routes every Discord API call through our own
        # Cloudflare Worker instead (worker/discord-proxy.js; e.g. https://meso-discord.<you>.workers.dev/api/v10), which checks DISCORD_PROXY_KEY.
        # Blank = call discord.com directly.
        self.discord_api_base = os.environ.get("DISCORD_API_BASE", "").strip().rstrip("/")
        self.discord_proxy_key = os.environ.get("DISCORD_PROXY_KEY", "").strip()
        # The rare loot log and monster collection board (loot.py), for customers with a linked Discord account. Needs DISCORD_BOT_TOKEN and
        # DISCORD_GUILD_ID above plus the channel; blank channel = the feature is off. No leaderboard channel = the board goes in the loot channel.
        self.discord_loot_channel_id = os.environ.get("DISCORD_LOOT_CHANNEL_ID", "")
        self.discord_leaderboard_channel_id = os.environ.get("DISCORD_LEADERBOARD_CHANNEL_ID", "")
        self.loot_min_value = float(os.environ.get("LOOT_MIN_VALUE", "1000000"))      # market value that makes a pickup "rare"

settings = Settings()


def gen_secret(nbytes=32):
    """For generating JWT_SIGNING_SECRET / LICENSE_KEY_PEPPER once at setup time: python -c "from app.config import gen_secret; print(gen_secret())" """
    return secrets.token_urlsafe(nbytes)
