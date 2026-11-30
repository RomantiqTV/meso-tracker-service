# Going live: exactly what to click

I can't do these four steps for you - they each need your own identity/bank details, which I'm not able to enter on your
behalf. Everything else (the server, the database schema, the website, the desktop client) is already built and tested;
these steps just connect it to real payments and email.

Budget about 30-45 minutes the first time.

## 1. Stripe (takes payments)

1. Go to https://dashboard.stripe.com/register and create an account (your bank details go here, for payouts).
2. **Products -> Add product.** Name: `Meso Tracker`. Pricing: **Recurring**, `$1.99`, **Monthly**. Save, then open the
   product and copy the **Price ID** (looks like `price_1Abc...`) - this is `STRIPE_PRICE_ID`.
2b. **Longer plans (optional).** On that same product, **Add another price** twice more: **Recurring**, `$8.00`,
    **Every 6 months**, and **Recurring**, `$10.00`, **Yearly**. Copy each Price ID - these are `STRIPE_PRICE_ID_6MO`
    and `STRIPE_PRICE_ID_YEARLY`. Skip either (or both) for now if you'd rather launch with Monthly only: the website's
    6 Months / Yearly buttons just show "not available yet" until the matching env var is set in Render (step 4) -
    nothing breaks, nothing needs a code change later, just add the env var whenever the Price exists.
3. **Developers -> API keys.** Copy the **Secret key** (`sk_live_...` once you're out of test mode, `sk_test_...` while
   testing) - this is `STRIPE_SECRET_KEY`. Copy the **Publishable key** too (`STRIPE_PUBLISHABLE_KEY`, not actually used
   server-side yet but worth saving).
4. **Developers -> Webhooks -> Add endpoint.** URL: `https://<your-render-api-url>/v1/webhooks/stripe` (you'll have this
   after step 3 below - come back and add it then). Events to send: `checkout.session.completed`,
   `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`,
   `invoice.payment_failed`. After creating it, copy the **Signing secret** (`whsec_...`) - this is
   `STRIPE_WEBHOOK_SECRET`.
5. Stay in **test mode** until you've run through a full purchase yourself with a test card (`4242 4242 4242 4242`, any
   future date/CVC) - the activity log below (step 5) shows how to watch it happen. Flip to live mode only once that works.

## 2. Resend (sends the licence-key email)

1. https://resend.com -> sign up.
2. **API Keys -> Create API Key** -> this is `RESEND_API_KEY`.
3. For real delivery to arbitrary customers, verify a sending domain under **Domains** (adds a couple of DNS records at
   your domain registrar) and set `EMAIL_FROM` to e.g. `Meso Tracker <hello@yourdomain.com>`. Until you do that, Resend's
   sandbox address `onboarding@resend.dev` works but only delivers to your own verified email - fine for testing, not for
   real customers.

## 3. Render (hosts the API, the database, and the website)

1. https://render.com -> sign up, connect your GitHub account.
2. Push this repo to a new GitHub repo (see the git commands at the bottom of this file).
3. In Render: **New -> Blueprint**, pick the repo. Render reads `render.yaml` and proposes three resources: the Postgres
   database, the `meso-tracker-api` web service, and the `meso-tracker-site` static site. Click **Apply**.
4. Open **meso-tracker-api -> Environment** and fill in the variables marked "from your own value" below (the ones Render
   generated itself - `DATABASE_URL`, `JWT_SIGNING_SECRET`, `LICENSE_KEY_PEPPER` - are already filled in and you don't
   need to touch them):
   - `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_ID`, `STRIPE_PUBLISHABLE_KEY` (from step 1)
   - `STRIPE_PRICE_ID_6MO`, `STRIPE_PRICE_ID_YEARLY` (from step 1, optional - from step 2b, only if you added those plans)
   - `RESEND_API_KEY`, `EMAIL_FROM` (from step 2)
   - `SITE_URL` - your static site's URL, e.g. `https://meso-tracker-site.onrender.com` (or your custom domain later)
   - `DOWNLOAD_URL` - where the packaged .exe will live; a GitHub Releases asset URL is the easiest option (see
     `../build/README.md` for building it). You can leave this blank and fill it in after your first build.
5. Copy the API service's URL (e.g. `https://meso-tracker-api.onrender.com`) and:
   - go back to Stripe step 1.4 and finish adding the webhook endpoint with this URL,
   - edit `website/index.html`'s `<meta name="meso-api-base" ...>` tag to this URL, commit, and push (Render redeploys
     the static site automatically).
6. **Pushing an update to everyone who already has the app, later:** build the new version (`build/build_release.py`),
   upload it somewhere stable (a new GitHub Release asset works well), then in **meso-tracker-api -> Environment** set:
   - `LATEST_VERSION` to the new version string (e.g. `1.1.0`) - every running copy sees this on its next phone-home
     (immediately if they're not logged in yet or their cached session just expired; within `SESSION_TTL_HOURS`,
     24h by default, for everyone already logged in) and shows a dismissable "update available" notice with a
     Download button. Nothing is forced.
   - `RELEASE_NOTES` (optional) - a one-line summary shown under that notice.
   - `MIN_SUPPORTED_VERSION` - only set this if the old version must stop working (e.g. you changed something the
     server no longer supports). Anyone on an older version is refused outright (a clear "please update" message,
     not a crash) until they install the new build. Leave it blank for an ordinary, optional update.
   - No code deploy needed for any of this - it's just env vars the server reads on each request.
7. Render's free tier spins a web service down after 15 minutes idle and takes ~30-50s to wake on the next request - the
   app's first login after a quiet period will just feel slow once, not broken. Upgrade the plan if that's not acceptable.

## 4. A domain (optional, later)

Render's `*.onrender.com` subdomains work fine to launch with. If you buy a real domain, that's a real purchase with
your own payment method, so do it yourself at a registrar of your choice, then follow Render's "Custom Domains" docs for
that service and update `SITE_URL` / the webhook URL / the `<meta>` tag to match.

## Running it locally first (recommended before touching Stripe live mode)

```
cd server
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
# set the env vars above (test-mode Stripe keys, a Postgres you have locally, any JWT_SIGNING_SECRET/LICENSE_KEY_PEPPER)
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

Open `website/index.html` directly in a browser (edit its `<meta name="meso-api-base">` to `http://127.0.0.1:8000`
first) and run through a test-mode purchase end to end.

## Pushing this repo to GitHub

```
cd F:\MesoTrackerService
git init
git add .
git commit -m "Meso Tracker licence server, site, and client"
git branch -M main
git remote add origin https://github.com/<you>/meso-tracker-service.git
git push -u origin main
```

## Opt-in failed-read contributions (free)

The app can send small crops of pickup lines it could not read (only for customers who switch "Help improve Meso Tracker" on) to `POST /v1/contrib`, which stores them in a **separate** Postgres so image bytes never touch the licence database.

1. Create a second free Neon project (console.neon.tech -> New project, e.g. `meso-contrib`). The free tier is 0.5 GB; a crop is 1-3 KB, so roughly 200,000 fit.
2. Copy its connection string (the **pooled** one is fine) and add it to the `meso-tracker-api` service in Render as `CONTRIB_DATABASE_URL`. The table is created on first use. Unset = the feature answers 503 and the app backs off for 6 hours.
3. Optional caps (env, defaults shown): `CONTRIB_MAX_MB=300` (stop accepting at this total; keeps you well inside the free tier) and `CONTRIB_PER_DAY=300` (per licence per day).
4. Pull the data to your PC with `server/scripts/pull_contrib.py` (needs `CONTRIB_DATABASE_URL` in your shell); `--delete-after` frees space once it is downloaded. The uploader column is a keyed hash; no email or licence id is stored.

## Free trial, no card (5 days)

How it works: the website's "Try it free" form posts the email to `POST /v1/trial`. The server creates a customer, a licence and a `trials` row, and EMAILS the licence key (that email is the verification).
The 5 days start the first time the app activates with that key, not at sign-up. While it runs, the account shows status `trialing` with the end date; when the days are up `/v1/activate` and `/v1/status` answer
402 "Your free trial has ended", and the app stops (a running app notices within ~20 minutes: `license/trialwatch.py`). Paying later with the same email keeps the same licence key (no second key).

- **Database:** migration `002_trials.sql` (tables `trials`, `trial_devices`) runs by itself the first time the new server version boots. Nothing to run by hand. To undo a bad deploy, the old server ignores both tables.
- **Env vars (all optional, in Render):** `TRIAL_DAYS` (default 5), `TRIAL_ENABLED` (`0` switches sign-ups off, the site then shows an error), `TRIAL_PER_IP_PER_DAY` (default 3).
- **Abuse limits:** one trial per mailbox (`+tags` and gmail dots ignored), one per PC (the app's hashed device id), a few per IP per day, throwaway-mail domains refused (`trials.DISPOSABLE`). It stops the casual repeat, not someone with many mailboxes AND many PCs.
- **Trial lengths on a running copy:** the session token and the offline grace given to a trial are capped to the time it has left, so a copy that never reaches the server still stops on time.
- **Look at the trials:** `SELECT c.email, t.created_at, t.started_at, s.current_period_end, s.status FROM trials t JOIN customers c ON c.id=t.customer_id JOIN subscriptions s ON s.stripe_subscription_id='trial_'||t.id::text ORDER BY t.created_at DESC;`
- **Give someone a fresh trial:** delete their `customers` row (cascades to trials, licences, devices) and let them sign up again.
- **Old apps (1.3.6 and earlier) work with trials:** they show the server's "trial ended" text as "subscription isn't active", and "Manage billing" opens the pricing page for a trial customer. Only 1.3.7+ shows the trial status, the login-window link and the live end-of-trial check.
- **Not built (on purpose):** reminder emails before the trial ends (Render's free tier has no scheduler); the app's Account tab shows the days left instead.

## Discord Subscriber role (optional)

Customers can click **Connect Discord** in the app (Settings > Account). The server then gives them the **Subscriber** role in the Meso Tracker
Discord server while their subscription is active, and takes it away when it ends (Stripe events, the app's periodic check, and a sweep at most
every 6 hours started by Render's health checks, so no cron job). Buying, the trial and the app never depend on Discord: if any value below is
missing the feature is simply off, and a Discord outage only delays a role change. No Discord tokens are stored, only the user id and name.

1. Discord Developer Portal > the Meso Tracker application > **OAuth2**: add the redirect `https://meso-tracker-api.onrender.com/v1/discord/callback`,
   and copy the **Client ID** and **Client Secret**.
2. The same application's bot must be in the server with **Manage Roles** and **Create Invite**, and its role must sit above Subscriber.
3. Render > meso-tracker-api > Environment:
   - `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET` (secret), `DISCORD_BOT_TOKEN` (secret)
   - `DISCORD_GUILD_ID`, `DISCORD_SUBSCRIBER_ROLE_ID` (right-click > Copy ID with Developer Mode on)
   - `DISCORD_REDIRECT_URI` = the redirect from step 1, exactly
   - optional: `DISCORD_TRIAL_ROLE_ID` (a role for live free trials), `DISCORD_INVITE_URL` (button on the "connected" page)

## The Hunting Board (optional)

Customers who switch on **Settings > Hunting Board > Share my live hunt** in the app get a live card in the Discord channel #current-grinds while
they farm: a drawn parchment-scroll image (app/hunt_art.py, Pillow, fonts and Twemoji in app/assets/hunt, see LICENSES.md there) plus the same
facts as text, in a Components V2 message, showing only the numbers they chose to share. A drawn notice board pinned at the top lists everyone
hunting; when a hunt ends the card comes down and, if they chose it, a "Hunt complete" recap goes to #hunt-log. Cards whose app stops sending are
taken down after 6 minutes (checked from Render's health checks). Every Discord call runs on one background thread; licences never depend on it.

Render > meso-tracker-api > Environment (uses `DISCORD_BOT_TOKEN` and `DISCORD_GUILD_ID` from the section above):
- `DISCORD_HUNT_CHANNEL_ID` = the #current-grinds channel id (blank = the feature is off)
- `DISCORD_HUNTLOG_CHANNEL_ID` = the #hunt-log channel id (blank = no recaps)

## Discord proxy (only if Discord blocks Render)

Discord's Cloudflare protection sometimes blocks the shared outgoing IP addresses of hosts like Render for hours ("Discord is busy" on the
Connect Discord page; `discord 429 ... kind=cloudflare` in the logs). The fix is to send the server's Discord API calls through our own
Cloudflare Worker, `worker/discord-proxy.js`: it forwards only to https://discord.com/api/v10, only with the right key, and returns Discord's
answers unchanged.

1. Cloudflare dashboard > Workers & Pages > Create > Worker, name it `meso-discord`, Deploy, then Edit code: replace everything with
   `worker/discord-proxy.js` and Deploy.
2. The Worker > Settings > Variables and Secrets > Add: type Secret, name `PROXY_KEY`, a long random value.
3. Render > meso-tracker-api > Environment: `DISCORD_API_BASE` = `https://meso-discord.<your-subdomain>.workers.dev/api/v10`,
   `DISCORD_PROXY_KEY` = the same random value. Leave both blank to call Discord directly again.

