"""The browser tracker's login. Same credentials as the desktop app (email + licence key), but its own slot: signing in here does not touch the PC the
desktop app is activated on.

One connection per licence: logging in claims the slot, the page sends a heartbeat every BEAT_S seconds, and a second login is refused until the first
signs out or has been silent for STALE_S. The reader files are only handed to whoever holds the slot."""
import secrets

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr

from . import db, loot, memo, prices, ratelimit, repo, security

BEAT_S = 20
STALE_S = 75
TOKEN_HOURS = 2                       # renewed by every heartbeat
FILES = ("reader.wasm", "core.json", "hud.json", "ocr_rec.onnx", "icons.json", "categories.json")
IN_USE = "This account is already tracking in another browser or tab. Close it there (or wait a minute if it crashed), then sign in again."


class LootBody(BaseModel):
    drops: list[dict] = []
    species: list[str] = []
    kills: dict = {}
    batch: str = ""


class LoginBody(BaseModel):
    email: EmailStr
    license_key: str
    previous_session: str = ""        # this tab's last session id, so a page reload gets its own slot straight back


def build_router(settings, authenticate, client_ip):
    router = APIRouter(prefix="/v1/web")
    secret = settings.jwt_secret + ":web"                     # a browser token is useless to the desktop endpoints, and the other way round

    def token_for(cid, lid, sid):
        return security.issue_session(secret, cid, lid, sid, TOKEN_HOURS)

    def read_token(token):
        try:
            p = security.verify_session(secret, token)
            return p["cid"], p["lid"], p["hwid"]              # the hwid field carries the browser session id
        except (security.TokenError, ValueError, KeyError):
            raise HTTPException(401, "Please sign in again")

    def bearer(authorization):
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Please sign in again")
        return read_token(token.strip())

    @router.post("/login")
    def login(body: LoginBody, request: Request):
        email = body.email.strip().lower()
        if not ratelimit.allow("weblogin:" + client_ip(request), max_per_window=10, window_s=60) or not ratelimit.allow("webmail:" + email, max_per_window=10, window_s=60):
            raise HTTPException(429, "Too many attempts, try again in a minute")
        sid = secrets.token_hex(16)
        previous = body.previous_session[:64]
        with db.connect() as conn:
            cur = conn.cursor()
            customer, lic = authenticate(cur, email, body.license_key)
            lid = str(lic["id"])
            if memo.web_slots.busy(lid, previous, STALE_S) or not repo.claim_web_session(cur, lic["id"], sid, previous, STALE_S):
                raise HTTPException(409, IN_USE)
            trial = repo.get_trial(cur, customer["id"])
            if trial and trial["status"] == "trialing" and trial["started_at"] is None:
                repo.start_trial(cur, trial["id"], trial.get("days") or settings.trial_days)     # signing in here counts as opening the app: the days start now
            conn.commit()
        memo.web_slots.take(lid, sid)
        return {"token": token_for(str(customer["id"]), str(lic["id"]), sid), "session": sid, "beat_seconds": BEAT_S, "files": list(FILES)}

    @router.post("/beat")
    def beat(authorization: str = Header(default="")):
        cid, lid, sid = bearer(authorization)
        if not memo.web_slots.live(db.connect, lid):
            with db.connect() as conn:
                repo.end_web_session(conn.cursor(), lid, sid)
                conn.commit()
            memo.web_slots.drop(lid, sid)
            raise HTTPException(402, "Your subscription isn't active any more")
        if not memo.web_slots.holds(db.connect, lid, sid):
            raise HTTPException(409, IN_USE)
        return {"token": token_for(cid, lid, sid)}

    @router.post("/logout")
    async def logout(request: Request):
        """Body = the token as plain text: that is what a closing page can still send (navigator.sendBeacon)."""
        _cid, lid, sid = read_token((await request.body()).decode("ascii", "ignore").strip()[:2000])
        with db.connect() as conn:
            repo.end_web_session(conn.cursor(), lid, sid)
            conn.commit()
        memo.web_slots.drop(lid, sid)
        return {"ok": True}

    @router.get("/files/{name}")
    def files(name: str, authorization: str = Header(default="")):
        _cid, lid, sid = bearer(authorization)
        if name not in FILES:
            raise HTTPException(404)
        if not memo.web_slots.holds(db.connect, lid, sid):
            raise HTTPException(409, IN_USE)
        with db.connect() as conn:
            content = repo.get_web_file(conn.cursor(), name)
        if content is None:
            raise HTTPException(503, "The browser tracker isn't available yet")
        return Response(content, media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

    @router.get("/prices")
    def market_prices(authorization: str = Header(default="")):
        """The shared market price list (the same one GET /v1/prices gives the desktop app), for whoever holds the slot."""
        _cid, lid, sid = bearer(authorization)
        if not ratelimit.allow("webprices:" + lid, max_per_window=10, window_s=60):
            raise HTTPException(429, "Too many requests, try again shortly")
        if not memo.web_slots.holds(db.connect, lid, sid):
            raise HTTPException(409, IN_USE)
        row = memo.price_list.get(db.connect)
        if not row:
            raise HTTPException(503, "No price list yet")
        return prices.payload(row["generated_at"], row["items"])

    # ---- rare loot log and leaderboards (app/loot.py): the same rules as POST /v1/loot/*, for the licence holding the browser slot
    def loot_caller(authorization, key):
        if not loot.enabled(settings):
            raise HTTPException(503, "The loot log isn't available right now")
        cid, lid, sid = bearer(authorization)
        if not ratelimit.allow(key + cid, max_per_window=6, window_s=60):
            raise HTTPException(429, "Too many updates")
        if not memo.web_slots.holds(db.connect, lid, sid):
            raise HTTPException(409, IN_USE)
        return cid

    @router.post("/loot/report")
    def loot_report(body: LootBody, authorization: str = Header(default="")):
        cid = loot_caller(authorization, "webloot:")
        allow = lambda key: ratelimit.allow(key, max_per_window=loot.MAX_POSTS_PER_HOUR, window_s=3600)
        with db.connect() as conn:
            linked, jobs = loot.report(settings, conn, cid, body.drops, body.species, allow, body.kills, body.batch)
        loot.worker(settings, db.connect).submit(jobs)
        return {"ok": True, "linked": linked, "min_value": settings.loot_min_value}

    @router.post("/loot/forget")
    def loot_forget(authorization: str = Header(default="")):
        cid = loot_caller(authorization, "weblootoff:")
        with db.connect() as conn:
            jobs = loot.forget(conn, cid)
        loot.worker(settings, db.connect).submit(jobs)
        return {"ok": True}

    return router
