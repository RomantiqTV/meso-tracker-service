import { loadReader } from "./reader.js";

let app, wantReport = false, session = null, signedIn = true, ready;
const times = [];                                                            // how long recent frames took, ms
let hud = null, hudBusy = false, lastHud = 0;
const send = o => postMessage(o);

// potions, map name, drops and prices run in their own worker so they can never make this one miss a pickup line
function startHud() {
  if (!session.files.includes("hud.json")) return;
  hud = new Worker("hudworker.js", { type: "module" });
  hud.onmessage = e => {
    const d = e.data;
    if (d.hudIdle) { hudBusy = false; return; }
    if (d.ocrResult) {                                      // the model has read a line the pixel reader could not
      const unnamed = app.ocrFinish(d.ocrResult.id, d.ocrResult.read);
      if (unnamed) send({ unrecognised: unnamed });
      return;
    }
    if (d.hudReady) app.ocrEnable(true);
    if (d.hudError) app.ocrEnable(false);
    // what drops here is likelier to be what was picked up
    if (d.hud && d.hud.monsters !== undefined) app.setDrops(((d.hud.monsters && d.hud.monsters.mobs) || []).flatMap(m => m.drops.map(x => x.item)));
    send(d);
  };
  hud.onerror = e => { send({ hudError: "Potions and map name are unavailable: " + (e.message || "the reader did not start") }); app.ocrEnable(false); hud = null; };
  hud.postMessage({ session: { api: session.api, token: session.token } });
}

function signedOut(message) { if (signedIn) { signedIn = false; send({ signedOut: message }); } }

async function api(path, options = {}) {
  const r = await fetch(session.api + path, { ...options, headers: { Authorization: "Bearer " + session.token }, cache: "no-store" });
  if ([401, 402, 409].includes(r.status)) {
    const d = await r.json().catch(() => ({}));
    signedOut(d.detail || "Please sign in again.");
  }
  if (!r.ok) throw new Error("server answered " + r.status);
  return r;
}

// keeps this account's single connection. Timers in a worker keep running while the tab is in the background.
async function beat() {
  if (!signedIn) return;
  try {
    session.token = (await (await api("/v1/web/beat", { method: "POST" })).json()).token;
    send({ token: session.token });
    if (hud) hud.postMessage({ token: session.token });
  }
  catch (e) { console.warn("heartbeat failed", e); }
}

async function load() {
  const file = async name => new Uint8Array(await (await api("/v1/web/files/" + name)).arrayBuffer());
  const [wasm, core] = await Promise.all([file("reader.wasm"), file("core.json")]);
  app = await loadReader(wasm);
  app.initCore(core);
  send({ ready: true, itemNames: app.itemNames() });
}

function stats() {
  const s = app.stats(true), sorted = [...times].sort((a, b) => a - b);
  const at = q => sorted.length ? Math.round(sorted[Math.floor(q * (sorted.length - 1))] * 10) / 10 : 0;
  s.ms_median = at(0.5);
  s.ms_p95 = at(0.95);
  return s;
}

onmessage = async e => {
  if (e.data.session) {
    session = e.data.session;
    setInterval(beat, session.beat * 1000);
    ready = load().then(startHud).catch(err => send({ status: "Could not load the tracker: " + (err && err.message || err) }));
    return;
  }
  if (e.data.hudSettings) { if (hud) hud.postMessage({ settings: e.data.hudSettings }); else ready.then(() => hud && hud.postMessage({ settings: e.data.hudSettings })); return; }
  if (e.data.priceNames) { if (hud) hud.postMessage({ names: e.data.priceNames }); else ready.then(() => hud && hud.postMessage({ names: e.data.priceNames })); return; }
  if (e.data.aliases) { ready.then(() => app && app.setAliases(e.data.aliases)); return; }
  if (e.data === "reset") { times.length = 0; return app.reset(); }
  if (e.data === "report") { wantReport = true; return; }
  if (!e.data.readable) return;
  await ready;
  const reader = e.data.readable.getReader();
  let rects = null, bufs = null, size = "", gameSize = "", lastLocate = -1e9, lastExp = -1e9, lastStats = 0, said = "";
  const say = s => { if (s !== said) send({ status: said = s }); };
  for (;;) {
    const { value: f, done } = await reader.read();
    if (done) break;
    if (!signedIn) { f.close(); break; }
    try {
      const w = f.visibleRect.width, h = f.visibleRect.height, now = performance.now();
      if (`${w}x${h}` !== size) { size = `${w}x${h}`; rects = null; lastLocate = -1e9; }
      // find the game: at once when the captured picture changes size (a new game resolution), then every second in case it changed or moved inside the same picture
      if (now - lastLocate > (rects ? 1000 : 250)) {
        lastLocate = now;
        const full = new Uint8Array(w * h * 4);
        await f.copyTo(full, { format: "RGBA" });
        if (app.locate(full, w, h)) {
          rects = app.rects();
          bufs = rects.map(r => new Uint8Array(r[2] * r[3] * 4));
          const [cw, ch] = app.geo(), found = `${cw}×${ch}`;
          if (found !== gameSize) { if (gameSize) send({ gameSize: found }); gameSize = found; }
          say("Tracking.");
        } else if (!rects) say(`Looking for the game (captured picture is ${w}×${h}). It needs a 1366×768, 1920×1080 or 2560×1440 game window with the bottom bar visible.`);
      }
      if (rects) {
        const wantExp = now - lastExp > 1000;
        const area = r => ({ rect: { x: r[0], y: r[1], width: r[2], height: r[3] }, format: "RGBA" });
        await f.copyTo(bufs[0], area(rects[0]));
        if (wantExp) { await f.copyTo(bufs[1], area(rects[1])); lastExp = now; }
        const began = performance.now();
        app.frame(bufs[0], wantExp ? bufs[1] : null, now / 1000);
        times.push(performance.now() - began);
        if (times.length > 600) times.splice(0, 300);
        for (let job; hud && (job = app.ocrNext());) hud.postMessage({ ocr: job }, job.tensors.map(t => t.data.buffer));
        if (hud && !hudBusy && now - lastHud > 600) {
          const geo = app.geo();
          if (geo) {
            hudBusy = true; lastHud = now;
            const copy = f.clone();
            hud.postMessage({ frame: copy, geo, now: now / 1000 }, [copy]);
          }
        }
      }
      if (wantReport) {
        wantReport = false;
        const c = new OffscreenCanvas(w, h); c.getContext("2d").drawImage(f, 0, 0);
        send({ report: { picture: await c.convertToBlob({ type: "image/png" }), data: { captured: size, browser: navigator.userAgent, ...stats() } } });
      }
      if (now - lastStats > 500) {
        lastStats = now;
        send({ stats: stats() });
      }
    } catch (err) { say("Error: " + (err && err.message || err)); console.error(err); }
    finally { f.close(); }
  }
  send({ ended: true });
};
