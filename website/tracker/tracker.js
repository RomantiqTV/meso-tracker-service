// Sign-in, screen capture, the reader worker and the pop-out window. Maths is in model.js, drawing in ui.js and overlay.js.
// The reading happens in worker.js, with files the server only gives to a signed-in session.
(function () {
  "use strict";
  const API = document.querySelector('meta[name="meso-api-base"]').content;
  let worker = null, stream = null, token = null, model = null, popup = null;
  // the licence this tab signed in with (memory only): the Discord link endpoints ask for it
  let creds = null, discordName = null, discordNote = "", loot = null;
  const remember = (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} };
  const recall = k => { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } };
  const forget = k => { try { localStorage.removeItem(k); } catch (e) {} };          // "meso_key" is only kept while Remember me is ticked
  let storage;
  try { storage = window.localStorage; storage.getItem("meso_settings"); }
  catch (e) { const m = new Map(); storage = { getItem: k => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) }; }

  let monstersPanel = null, namingPanel = null;
  // the settings that came later than ui.js: any control with data-setting="name"
  const extras = () => document.querySelectorAll("[data-setting]");
  function showExtras(s) {
    for (const el of extras()) {
      if (el.type === "checkbox") el.checked = Boolean(s[el.dataset.setting]);
      else if (el !== document.activeElement) el.value = String(s[el.dataset.setting]);
      if (el.dataset.setting === "slotRows") el.disabled = Boolean(s.autoRows);
    }
  }
  function draw() {
    const names = worker ? model.needPrices() : [];
    if (names.length) worker.postMessage({ priceNames: names });
    const view = model.view();
    MesoUI.render(view);
    if (monstersPanel) monstersPanel.update(view);
    if (namingPanel) namingPanel.update(view);
    const where = document.getElementById("diag-map");
    if (where) where.textContent = view.map.name || (view.map.located ? "–" : "minimap hidden");
    if (popup) popup.overlay.update(view, model.settings());
  }
  const settingsChanged = () => { const s = model.settings(); MesoUI.setSettings(s); showExtras(s); draw(); };
  const historyChanged = () => MesoUI.setHistory(model.runs());

  function download(content, name, type) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(content instanceof Blob ? content : new Blob([content], { type }));
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  }
  const stamp = iso => new Date(iso || Date.now()).toISOString().slice(0, 19).replace(/[:T]/g, "-");

  // the shared game window is stuck on an old picture: ask for it to be shared again
  let frozen = false;
  function showFrozen(now) {
    if (now === frozen) return;
    frozen = now;
    document.getElementById("live-frozen").hidden = !now;
    document.title = now ? "\u26a0 Game picture frozen - Meso Tracker" : pageTitle;
  }
  const pageTitle = document.title;
  // Sharing only the game window makes Chrome capture it the slow way while anything (the pop-out) covers it, which can make the game lag.
  // Said once a visit, before the picker, until the player ticks "don't show again". -> true if the warning is now on screen
  let tipSeen = false;
  function overlayTip() {
    const box = document.getElementById("overlay-tip");
    if (tipSeen || !box || !box.showModal || recall("meso_overlay_tip") === "off") return false;
    if (!box.open) box.showModal();
    return true;
  }
  function closeTip(go) {
    if (document.getElementById("overlay-tip-never").checked) remember("meso_overlay_tip", "off");
    document.getElementById("overlay-tip").close();
    if (go) { tipSeen = true; actions.start(); }          // still inside the click, so the picker may open
  }
  // Chrome only opens the picker straight after a click. -> the shared video, or null if none was picked
  async function pickCapture(surface = "window") {
    // the game window is preferred, so nothing else on the computer is shared; the whole screen is the player's own choice
    // without a large maximum Chrome shrinks a 2560x1440 window (plus its title bar) to fit 1440 high, and nothing can be read
    try { return await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 30, displaySurface: surface, width: { max: 7680 }, height: { max: 4320 } }, audio: false }); }
    catch (e) { MesoUI.toast("Nothing was picked."); return null; }
  }
  function readCapture(picked) {
    stream = picked;
    const track = stream.getVideoTracks()[0];
    const p = new MediaStreamTrackProcessor({ track });
    worker.postMessage({ readable: p.readable, surface: track.getSettings().displaySurface }, [p.readable]);
  }
  function stopCapture() {
    showFrozen(false);
    if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
    model.setCapturing(false);
  }

  function showLogin(message) {
    model.stash();
    if (worker) { worker.terminate(); worker = null; }
    stopCapture();
    closePopup();
    token = null; creds = null; discordName = null; discordNote = "";
    if (loot) loot.clear();
    showDiscord();
    document.getElementById("layout-picker")?.close();
    MesoUI.setBusy(false, "");
    MesoUI.showLogin(message || "");
  }

  // item pictures come from the server like the reader files do; without them the page shows letters
  async function loadPictures() {
    try {
      const r = await fetch(API + "/v1/web/files/icons.json", { headers: { Authorization: "Bearer " + token } });
      if (r.ok) { MesoRace.setPictures(await r.json()); draw(); }
    } catch (e) {}
  }

  // what kind of thing each item is, for the pictures in Latest pickups; without it they show as plain "Item" rows
  async function loadCategories() {
    try {
      const r = await fetch(API + "/v1/web/files/categories.json", { headers: { Authorization: "Bearer " + token } });
      if (r.ok) { MesoRace.setCategories(await r.json()); draw(); }
    } catch (e) {}
  }

  function startApp(session, email) {
    token = session.token;
    if ((session.files || []).includes("icons.json")) loadPictures();
    if ((session.files || []).includes("categories.json")) loadCategories();
    MesoUI.showApp({ email });
    model.setStatus("loading", "Loading, a few seconds...");
    worker = new Worker("worker.js", { type: "module" });
    worker.onmessage = onWorker;
    model.newReader();
    worker.postMessage({ session: { api: API, token: session.token, beat: session.beat_seconds, files: session.files } });
    worker.postMessage({ hudSettings: model.hudSettings() });
    worker.postMessage({ aliases: model.aliases() });
    settingsChanged();
    historyChanged();
    const chosen = model.settings();
    if (!chosen.layout && window.MesoLayoutPicker) MesoLayoutPicker.open("", chosen.theme, {
      theme: id => actions.setSetting("theme", id),
      done: layout => { if (token) actions.setSetting("layout", layout); },          // not when signing out closed it
    });
    if (model.recovered) { model.recovered = false; MesoUI.toast("Your last unsaved run is in Previous runs."); }
  }

  function onWorker(e) {
    const d = e.data;
    if (d.token) token = d.token;
    if (d.signedOut) return showLogin(d.signedOut);
    if (d.ready) model.setStatus("ready", "Ready.");
    if (d.gameSize) MesoUI.toast(`Game size changed to ${d.gameSize}. Tracking has adjusted.`);
    if (d.itemNames && namingPanel) namingPanel.setNames(d.itemNames);
    if (d.unrecognised && stream) model.unrecognised(d.unrecognised);
    if (d.frozen !== undefined && stream) {
      showFrozen(d.frozen);
      model.setStatus(d.frozen ? "looking" : "tracking", d.frozen ? "Picture frozen. See the tracker page." : "Tracking.");
    }
    if (d.status && !frozen) {
      const s = d.status;
      model.setStatus(s === "Tracking." ? "tracking" : s.startsWith("Looking") ? "looking" : "error", s);
    }
    if (d.ended) { stopCapture(); model.setStatus("stopped", "Capture stopped."); model.stash(); }
    // the worker is told how far the page has counted; a message ignored here is simply sent again
    if (d.stats && stream) { model.feed(d.stats); worker.postMessage({ have: model.counted() }); }
    if (d.hud && stream) {
      const said = model.hud(d.hud);
      if (said) { settingsChanged(); MesoUI.toast(said, "good"); }
    }
    if (d.prices) model.setPrices(d.prices);
    if (d.hudError) MesoUI.toast(d.hudError);
    if (d.report) {
      const at = stamp();
      if (d.report.picture) download(d.report.picture, `meso-browser-${at}.png`);
      download(JSON.stringify(d.report.data, null, 1), `meso-browser-${at}.json`, "application/json");
    }
    draw();          // worker messages keep the numbers moving while this tab is in the background, where timers are slowed down
  }

  // the overlay's real size: the top bar's width depends on what is in it, and the panel's height on how many potions it lists, so lay it out
  // off screen and measure
  function overlaySize() {
    const s = model.settings(), size = MesoOverlay.size(s), bar = s.overlayStyle === "bar";
    const probe = document.createElement("div");
    probe.style.cssText = "position:absolute;left:-9999px;top:0;width:" + (bar ? "max-content" : size.width + "px");
    document.body.appendChild(probe);
    const o = MesoOverlay.mount(probe, actions, { monsters: true });
    o.update(model.view(), s);
    const width = probe.offsetWidth, height = probe.offsetHeight;
    o.destroy(); probe.remove();
    if (!width || !height) return size;
    return bar ? { width: width + 30, height: height + 6 } : { width: size.width, height: height + 2 };          // + the close button the pop-out adds
  }
  // only works straight after a click inside the pop-out; otherwise the window keeps its size
  function resizePopup() {
    const w = popup && popup.window;
    if (!w) return;
    const size = overlaySize();
    try { w.resizeBy(size.width - w.innerWidth, size.height - w.innerHeight); } catch (e) {}
  }

  async function popOut() {
    if (popup) { popup.window.focus(); return; }
    if (!window.documentPictureInPicture) return MesoUI.toast("The pop-out overlay needs Chrome or Edge on a computer.");
    let win;
    try { win = await documentPictureInPicture.requestWindow(overlaySize()); }
    catch (e) { return MesoUI.toast("The browser would not open the overlay window."); }
    win.document.title = "Meso Tracker";
    if (window.MesoLang) MesoLang.watch(win.document);
    win.document.body.style.margin = "0";
    const overlay = MesoOverlay.mount(win.document.body, actions, { monsters: true, onOpenSettings: () => { location.hash = "#settings"; window.focus(); } });
    popup = { window: win, overlay };
    win.addEventListener("pagehide", () => { overlay.destroy(); popup = null; });
    draw();
  }
  function closePopup() { if (popup) popup.window.close(); }

  const actions = {
    async login(email, key) {
      email = email.trim();
      MesoUI.setBusy(true, "Signing in... (the first time can take up to a minute)");
      let r, d = {};
      try {
        r = await fetch(API + "/v1/web/login", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, license_key: key.trim(), previous_session: sessionStorage.getItem("meso_session") || "" }) });
        d = await r.json().catch(() => ({}));
      } catch (err) { return showLogin("Couldn't reach the server. Check your connection and try again."); }
      if (r.status === 401) forget("meso_key");          // a saved key that no longer works is not tried again
      if (!r.ok) return showLogin(typeof d.detail === "string" ? d.detail : "Sign-in failed. Check your email and licence key.");
      remember("meso_email", email);
      const tick = document.getElementById("login-remember");
      if (tick && tick.checked) remember("meso_key", key.trim()); else forget("meso_key");
      try { sessionStorage.setItem("meso_session", d.session); } catch (err) {}
      MesoUI.setBusy(false, "");
      creds = { email, license_key: key.trim() };
      startApp(d, email);
      askDiscord();
    },
    signOut() {
      forget("meso_key");
      signOut(); showLogin();
      const tick = document.getElementById("login-remember"), field = document.getElementById("login-key");
      if (tick) tick.checked = false;
      if (field) field.value = "";
    },
    async start() {
      if (!worker || stream) return;
      if (!window.MediaStreamTrackProcessor) return MesoUI.toast("Tracking needs Chrome or Edge on a computer.");
      if (overlayTip()) return;
      const picked = await pickCapture();
      if (!picked) return;
      if (!worker || stream) { picked.getTracks().forEach(t => t.stop()); return; }          // signed out while the picker was open
      model.setStatus("looking", "Looking for the game...");          // before the worker gets the video, so its answer is not overwritten
      model.setCapturing(true);
      readCapture(picked);
      draw();
    },
    async reconnect() {
      if (!worker || !stream) return;
      const picked = await pickCapture("monitor");          // sharing the stuck window again does not reliably help; a screen does not get stuck
      if (!picked) return;
      if (!worker || !stream) { picked.getTracks().forEach(t => t.stop()); return; }
      const old = stream;
      readCapture(picked);          // the worker moves to the new share; the run and its totals carry on
      old.getTracks().forEach(t => t.stop());
      showFrozen(false);
      model.setStatus("looking", "Looking for the game...");
      draw();
    },
    stop() { stopCapture(); model.setStatus("stopped", "Capture stopped."); model.stash(); draw(); },
    toggle() { model.toggle(); draw(); },
    reset() { model.reset(); draw(); MesoUI.toast("Run reset."); },
    saveRun() {
      const r = model.saveRun();
      if (typeof r === "string") return MesoUI.toast(r);
      const s = model.settings();
      if (s.csvItems) download(model.runCsv(r.id, "items"), `meso-items-${stamp(r.startedAt)}.csv`, "text/csv");
      if (s.csvTimeline) download(model.runCsv(r.id, "timeline"), `meso-timeline-${stamp(r.startedAt)}.csv`, "text/csv");
      historyChanged();
      MesoUI.toast("Run saved.");
    },
    setSetting(key, value) {
      model.setSetting(key, value);
      settingsChanged();
      if (key === "lootShare" && !value) {          // switched off: the server deletes the collection
        if (loot) loot.clear();
        if (token && discordName) post("/v1/web/loot/forget", {}, true).catch(() => MesoUI.toast("Couldn't remove your leaderboard entries. Switch it on and off again later."));
      }
      if (worker && (key === "slotRows" || key === "autoRows" || key === "rateSources")) worker.postMessage({ hudSettings: model.hudSettings() });
      if (key === "overlayCollapsed" || key === "overlayStyle" || key === "mainFields" || key === "barFields" || key === "listRows" || key === "overlayMonsters" || key === "layout") resizePopup();
    },
    popOut,
    saveReport() { if (worker && stream) { worker.postMessage("report"); } else MesoUI.toast("Start tracking first."); },
    updateRun(id, changes) { model.updateRun(id, changes); historyChanged(); },
    deleteRun(id) { model.deleteRun(id); historyChanged(); },
    clearRuns() { model.clearRuns(); historyChanged(); },
    exportRuns() { download(model.exportRuns(), `meso-runs-${stamp().slice(0, 10)}.json`, "application/json"); },
    importRuns(fileText) { MesoUI.toast(model.importRuns(fileText)); historyChanged(); },
    exportRunCsv(id, kind) { const c = model.runCsv(id, kind); if (c) download(c, `meso-${kind}-${id}.csv`, "text/csv"); },
  };

  function signOut() { if (token) navigator.sendBeacon(API + "/v1/web/logout", token); }

  // ---- Discord and the rare loot log
  async function post(path, body, auth) {
    const headers = { "Content-Type": "application/json" };
    if (auth) headers.Authorization = "Bearer " + token;
    const r = await fetch(API + path, { method: "POST", headers, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(typeof d.detail === "string" ? d.detail : "The server said no (" + r.status + ")"), { status: r.status });
    return d;
  }
  function showDiscord() {
    const status = document.getElementById("discord-status"), button = document.getElementById("btn-discord");
    if (!status || !button) return;
    status.textContent = discordNote || (discordName ? "Connected as " + discordName : "Not connected (optional)");
    button.textContent = discordName ? "Disconnect" : "Connect Discord";
  }
  async function askDiscord() {
    if (!creds) return;
    try { discordName = (await post("/v1/discord/me", creds)).discord_username || null; discordNote = ""; } catch (e) {}
    showDiscord();
  }
  async function discordButton() {
    const mine = creds;
    if (!mine) return;
    if (discordName) {
      if (!confirm("Disconnect your Discord account? You'll lose the Subscriber role in the Meso Tracker Discord. Your subscription is not affected.")) return;
      try { await post("/v1/discord/unlink", mine); discordName = null; discordNote = ""; if (loot) loot.clear(); }
      catch (e) { discordNote = e.message; }
      return showDiscord();
    }
    const win = window.open("", "_blank");          // opened on the click, or the browser blocks it
    try {
      const d = await post("/v1/discord/link-start", mine);
      if (win) { win.opener = null; win.location.href = d.url; } else location.href = d.url;
    } catch (e) { if (win) win.close(); discordNote = "Couldn't connect Discord: " + e.message; return showDiscord(); }
    discordNote = "Approve Meso Tracker in the new tab. This updates by itself when you're done."; showDiscord();
    for (let i = 0; i < 75 && creds === mine && !discordName; i++) {
      await new Promise(r => setTimeout(r, 4000));
      try { discordName = (await post("/v1/discord/me", mine)).discord_username || null; } catch (e) {}
    }
    if (creds !== mine) return;
    discordNote = discordName ? "" : "Not connected yet. Click Connect Discord to try again."; showDiscord();
    if (discordName && model.settings().lootShare) MesoUI.toast("Discord connected. Rare loot and kill counts are now shared there; you can switch that off in Settings.", "good");
  }
  function lootTick() {
    if (loot && token) loot.tick(Boolean(discordName) && model.settings().lootShare, body => post("/v1/web/loot/report", body, true));
  }
  async function loadMonsters() {
    try {
      const d = await (await fetch("monster_exp.json")).json();
      loot = model.useLoot(cb => MesoLoot.create({ exp: d.exp, ...cb }));
    } catch (e) {}
  }

  function init() {
    model = MesoModel.create(storage);
    MesoUI.init({ actions });
    MesoUI.setSettings(model.settings());
    showExtras(model.settings());
    loadMonsters();
    document.getElementById("btn-discord")?.addEventListener("click", discordButton);
    setInterval(lootTick, 2000);
    for (const el of extras()) el.addEventListener("change", () => actions.setSetting(el.dataset.setting, el.type === "checkbox" ? el.checked : el.value));
    document.getElementById("overlay-tip-go")?.addEventListener("click", () => closeTip(true));
    document.getElementById("overlay-tip-cancel")?.addEventListener("click", () => closeTip(false));
    document.getElementById("btn-reconnect").addEventListener("click", () => actions.reconnect());
    const box = document.getElementById("live-monsters");
    if (box && window.MesoMonsters) monstersPanel = MesoMonsters.mount(box);
    const naming = document.getElementById("live-unnamed");
    if (naming && window.MesoNaming) namingPanel = MesoNaming.mount(naming, {
      name(id, name) {
        if (!model.nameItem(id, name)) MesoUI.toast("Saved. It will be named next time.");
        if (worker) worker.postMessage({ aliases: model.aliases() });
        draw();
      },
      skip(id) { model.skipUnnamed(id); draw(); },
    });
    MesoUI.setHistory(model.runs());
    MesoUI.showLogin("");
    const email = recall("meso_email"), key = recall("meso_key");
    const field = document.getElementById("login-email");
    if (field && email) field.value = email;
    if (email && key) {
      document.getElementById("login-remember").checked = true;
      document.getElementById("login-key").value = key;
      actions.login(email, key);
    }
    setInterval(() => { if (token) draw(); }, 250);
    addEventListener("pagehide", () => { model.stash(); closePopup(); signOut(); });        // closing the tab frees the account's slot straight away
    addEventListener("pageshow", e => { if (e.persisted) showLogin(); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
