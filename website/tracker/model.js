// Session maths, settings and saved runs. No DOM in here: tracker.js feeds it and ui.js draws what view() returns.
(function (root) {
  "use strict";
  const SETTINGS_KEY = "meso_settings", RUNS_KEY = "meso_runs", CURRENT_KEY = "meso_current_run";
  const SAMPLE_S = 15, MIN_RATE_S = 15, MAX_GAP_S = 5, MAX_SAMPLES = 2000, MAX_RUNS = 500;
  const RESUME_GRACE_MS = 2000;
  const MAIN_FIELDS = ["exp_gained", "kills", "kills_by_mob", "exp_per_hour", "level_pct_per_hour", "time_to_level", "mesos_picked_up", "mesos_per_hour", "items_picked_up",
    "item_value_npc", "item_list", "supplies_detail", "potion_cost_per_hour", "gross_per_hour", "net_per_hour"];
  const BAR_FIELDS = ["net_per_hour", "gross_per_hour", "exp_per_hour", "mesos_per_hour", "items_per_hour", "potion_cost_per_hour", "kills_per_hour"];
  const BAR_ITEMS = ["brand", "status", "exp_block", "loot_block", "potion_hr", "net_hr", "gross_hr", "exp_hr", "mesos_hr", "items_hr", "kills_hr", "exp_gained",
    "kills", "mesos_total", "items_total", "level_pct_hr", "time_to_level", "timer", "map", "btn_pause", "btn_reset", "btn_settings"];
  const DEFAULTS = {
    theme: "day", overlayStyle: "panel", overlayCollapsed: false,
    // net / hr needs potion prices, which the browser does not have yet, so the bar starts with figures it can fill
    barFields: ["exp_per_hour", "mesos_per_hour"],
    mainFields: MAIN_FIELDS.filter(k => k !== "kills_by_mob"),          // opt-in
    lootShare: true,                                                       // only does anything once Discord is connected
    topBarItems: ["brand", "status", "exp_block", "time_to_level", "loot_block", "btn_pause", "btn_reset", "btn_settings"],
    listRows: 6, itemSort: "recent", pickupCategories: "advanced", autoPauseS: 60, autoResume: true, levelUpCelebration: false,
    animations: !(root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches), csvItems: false, csvTimeline: false, overlayMonsters: true,
    priceMode: "highest", costBasis: "npc_buy", useAtShop: false, slotRows: 2, autoRows: true, monsterPriceMode: "highest", highValue: 50000, rateSources: "both",
    layout: "", overlayOther: null,          // "" = not chosen yet; overlayOther keeps the overlay rows of the layout not in use
  };
  const LAYOUTS = ["casual", "gamer", "competitive"];
  // Casual has its own, shorter overlay; Gamer and Competitive share one
  const OVERLAY_KEYS = ["barFields", "mainFields", "topBarItems", "overlayMonsters"];
  const CASUAL_OVERLAY = { barFields: ["exp_per_hour", "mesos_per_hour"], mainFields: ["time_to_level", "mesos_picked_up", "item_list"],          // the two rates are already in the rows above
    topBarItems: DEFAULTS.topBarItems, overlayMonsters: false };
  const RATE_SOURCES = { both: ["meowdb", "henesys"], henesys_first: ["henesys", "meowdb"], meowdb: ["meowdb"], henesys: ["henesys"], none: [] };

  // prices.PriceBook.item_value: what one picked-up item counts for
  function itemValue(p, mode) {
    if (!p) return null;
    const vendor = p.npc, market = p.market;
    if (mode === "vendor") return vendor ?? null;
    if (mode === "market") return market ?? vendor ?? null;
    return market != null && (vendor == null || market > vendor) ? market : vendor ?? null;
  }
  // prices.PriceBook.unit_cost: what one used potion costs
  const unitCost = (p, basis) => (p ? (basis === "market" ? p.market ?? p.shop : p.shop ?? p.market) ?? null : null);

  const num = v => (typeof v === "number" && isFinite(v) ? v : null);
  const text = (v, max) => (typeof v === "string" ? v.slice(0, max) : "");
  const clone = v => JSON.parse(JSON.stringify(v));

  function cleanSettings(raw) {
    const s = clone(DEFAULTS);
    if (!raw || typeof raw !== "object") return s;
    const pick = (k, allowed) => { if (allowed.includes(raw[k])) s[k] = raw[k]; };
    const list = (k, allowed) => { if (Array.isArray(raw[k])) s[k] = [...new Set(raw[k].filter(v => allowed.includes(v)))]; };
    const bool = k => { if (typeof raw[k] === "boolean") s[k] = raw[k]; };
    const int = (k, lo, hi) => { const v = Number(raw[k]); if (raw[k] !== "" && raw[k] != null && isFinite(v)) s[k] = Math.min(hi, Math.max(lo, Math.round(v))); };
    pick("theme", root.MesoThemes ? root.MesoThemes.ids : ["day", "night", "slime", "pink_bean"]);
    pick("overlayStyle", ["panel", "bar"]);
    pick("pickupCategories", ["advanced", "maple"]);
    pick("itemSort", ["recent", "value", "qty", "name"]);
    pick("priceMode", ["highest", "vendor", "market"]); pick("monsterPriceMode", ["highest", "vendor", "market"]);
    pick("costBasis", ["npc_buy", "market"]); pick("rateSources", Object.keys(RATE_SOURCES));
    bool("useAtShop"); bool("autoRows"); bool("lootShare");
    list("barFields", BAR_FIELDS); list("mainFields", MAIN_FIELDS); list("topBarItems", BAR_ITEMS);
    bool("overlayCollapsed"); bool("overlayMonsters"); bool("levelUpCelebration"); bool("autoResume"); bool("animations"); bool("csvItems"); bool("csvTimeline");
    pick("layout", LAYOUTS);
    if (raw.overlayOther && typeof raw.overlayOther === "object") {
      const kept = cleanSettings({ ...raw.overlayOther });
      s.overlayOther = Object.fromEntries(OVERLAY_KEYS.map(k => [k, kept[k]]));
    }
    int("listRows", 3, 20); int("autoPauseS", 0, 3600); int("slotRows", 2, 3); int("highValue", 0, 1000000000);
    return s;
  }

  function cleanSample(p) {
    return { t: num(p && p.t) || 0, exp: num(p && p.exp), mesos: num(p && p.mesos), items: num(p && p.items), expPerHour: num(p && p.expPerHour), mesosPerHour: num(p && p.mesosPerHour) };
  }

  // anything read from storage or an imported file goes through this
  function cleanRun(r) {
    if (!r || typeof r !== "object" || num(r.durationS) === null || !text(r.id, 60) || isNaN(Date.parse(r.startedAt))) return null;
    const out = { id: text(r.id, 60), startedAt: new Date(r.startedAt).toISOString(), endedAt: isNaN(Date.parse(r.endedAt)) ? new Date(r.startedAt).toISOString() : new Date(r.endedAt).toISOString(),
      durationS: Math.max(0, r.durationS), label: text(r.label, 80), note: text(r.note, 1000) };
    for (const k of ["exp", "expPerHour", "pctPerHour", "kills", "mesos", "mesosPerHour", "itemsCount", "itemValue", "potionCost", "net", "netPerHour"]) out[k] = num(r[k]);
    out.map = text(r.map, 80);
    out.mobKills = Object.fromEntries(Object.entries(r.mobKills && typeof r.mobKills === "object" ? r.mobKills : {}).slice(0, 200).map(([k, v]) => [text(k, 80), num(v) || 0]));
    out.items = (Array.isArray(r.items) ? r.items : []).slice(0, 500).map(i => ({ name: text(i && i.name, 80), qty: num(i && i.qty) || 0, value: num(i && i.value) }));
    out.potions = (Array.isArray(r.potions) ? r.potions : []).slice(0, 40).map(i => ({ name: text(i && i.name, 80), used: num(i && i.used) || 0, cost: num(i && i.cost) }));
    out.samples = (Array.isArray(r.samples) ? r.samples : []).slice(0, MAX_SAMPLES).map(cleanSample);
    return out;
  }

  const csvCell = v => {
    let s = v == null ? "" : String(v);
    if (typeof v === "string" && /^[=+\-@\t\r]/.test(s)) s = "'" + s;          // stop a spreadsheet treating a name as a formula
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  };
  const csv = rows => rows.map(r => r.map(csvCell).join(",")).join("\r\n") + "\r\n";

  function create(storage, clock = () => Date.now()) {
    const load = (key, fallback) => { try { const v = JSON.parse(storage.getItem(key)); return v == null ? fallback : v; } catch (e) { return fallback; } };
    const store = (key, value) => { try { storage.setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; } };

    let settings = cleanSettings(load(SETTINGS_KEY, null));
    let runs = (load(RUNS_KEY, []) || []).map(cleanRun).filter(Boolean);
    const sortRuns = () => runs.sort((a, b) => Date.parse(b.startedAt) - Date.parse(a.startedAt));
    sortRuns();

    let status = { phase: "loading", message: "Loading, a few seconds..." }, capturing = false;
    let run, seenLines = 0, lastBar = null, lastPct = null, game = emptyGame();
    function emptyGame() { return { size: null, msPerFrame: null, expBar: null, expPct: null, lines: 0 }; }
    // from the second reader: what is in the quickslots, where you are, what drops there, and what things are worth
    let hudSlots = null, map = { name: "", location: "", located: true }, monsters = null;
    const prices = new Map(), asked = new Set(), usedBefore = new Map();
    // item lines nothing could name: their pictures, and what the player has said such a read really is
    const unnamed = new Map();
    let aliases = load("meso_aliases", {});
    if (!aliases || typeof aliases !== "object" || Array.isArray(aliases)) aliases = {};

    function newRun(label) {
      run = { id: "r" + clock().toString(36) + Math.random().toString(36).slice(2, 6), startedAt: null, label: label || "", running: true, autoPaused: false,
        durationS: 0, pausedAt: 0, mesos: 0, feedExp: 0, killExp: 0, barExp: 0, sawExp: false, pctGained: null, kills: 0, pickedUp: 0, items: new Map(), potions: new Map(), mapTime: new Map(),
        samples: [], nextSample: SAMPLE_S, counted: new Set(), recent: [], picks: 0, mobKills: new Map(),
        last: clock(), lastActivity: clock() };
    }
    newRun("");
    // which monster each kill was (loot.js); set up by tracker.js once the EXP table is loaded
    let loot = null;
    const mobsHere = () => (monsters && monsters.known !== false && monsters.mobs) || [];

    const expTotal = () => (run.sawExp ? Math.max(run.feedExp, run.barExp) : null);
    const rate = v => (v == null || run.durationS < MIN_RATE_S ? null : Math.round(v * 3600 / run.durationS));
    const hasData = () => run.durationS >= MIN_RATE_S && (run.mesos > 0 || run.pickedUp > 0 || (expTotal() || 0) > 0 || run.potions.size > 0);

    function pricedItems() {
      return [...run.items.values()].map(i => {
        const p = i.unknown ? null : prices.get(i.name);
        let each = itemValue(p, settings.priceMode);
        if (settings.useAtShop && p && (i.tab || "").toLowerCase() === "use" && p.shop != null) each = p.shop;
        return { name: i.name, qty: i.qty, valueTotal: each == null ? null : each * i.qty, unknown: i.unknown, lastT: i.lastT };
      });
    }
    // every potion used this run, plus the ones sitting in the quickslots that have not been used yet
    function potionRows() {
      const rows = [...run.potions.values()].map(p => ({ ...p }));
      for (const s of hudSlots || []) if (s.item && !rows.some(r => r.slot === s.slot && r.item === s.item)) rows.push({ slot: s.slot, key: s.key, item: s.item, used: 0 });
      return rows.map(r => {
        const each = unitCost(prices.get(r.item), settings.costBasis);
        return { name: r.item, item: r.item, key: r.key, used: r.used, cost: each == null ? null : each * r.used };
      });
    }
    function money() {
      const items = pricedItems(), potions = hudSlots ? potionRows() : null;
      const value = prices.size ? items.reduce((a, i) => a + (i.valueTotal || 0), 0) : null;
      const cost = potions ? potions.reduce((a, p) => a + (p.cost || 0), 0) : null;
      const gross = value == null ? null : run.mesos + value;
      return { items, potions, value, cost, gross, net: gross == null || cost == null ? null : gross - cost };
    }
    const mainMap = () => [...run.mapTime].sort((a, b) => b[1] - a[1]).map(x => x[0])[0] || map.name || "";

    function advance() {
      const now = clock(), dt = Math.max(0, (now - run.last) / 1000);
      run.last = now;
      if (!capturing || status.phase !== "tracking") { run.lastActivity = now; return; }
      if (run.running) {
        run.durationS += Math.min(dt, MAX_GAP_S);                    // a long gap means the computer slept: do not count it
        if (map.name) run.mapTime.set(map.name, (run.mapTime.get(map.name) || 0) + Math.min(dt, MAX_GAP_S));
        if (run.durationS >= run.nextSample && run.samples.length < MAX_SAMPLES) {
          run.nextSample = (Math.floor(run.durationS / SAMPLE_S) + 1) * SAMPLE_S;
          const e = expTotal();
          run.samples.push({ t: Math.round(run.durationS), exp: e, mesos: run.mesos, items: run.pickedUp, expPerHour: rate(e), mesosPerHour: rate(run.mesos) });
          store(CURRENT_KEY, record());
        }
        if (settings.autoPauseS > 0 && now - run.lastActivity > settings.autoPauseS * 1000) { run.running = false; run.autoPaused = true; }
      }
    }

    function activity() {
      run.lastActivity = clock();
      // only with "Auto-resume"; a pause by hand is not ended by a line that was still on its way when Pause was pressed
      if (!run.running && settings.autoResume && (run.autoPaused || clock() - run.pausedAt > RESUME_GRACE_MS)) { run.running = true; run.autoPaused = false; }
    }

    // one stats message from the reader. Its totals are never used directly: only what is new since the last message, so pause and reset are exact.
    function feed(s) {
      advance();
      const log = Array.isArray(s.log) ? s.log : [];
      const from = num(s.log_from) || 0;                              // the message holds the lines from this one on
      if (from + log.length < seenLines) seenLines = 0;               // a new reader was started
      const fresh = log.slice(Math.max(0, seenLines - from));
      seenLines = from + log.length;
      game = { size: s.size || null, msPerFrame: num(s.ms_median), expBar: num(s.exp_bar), expPct: num(s.exp_pct), lines: num(s.lines) || 0 };

      const bar = game.expBar, pct = game.expPct;
      const gained = bar != null && lastBar != null && bar > lastBar ? bar - lastBar : 0;
      let pctUp = 0;
      if (pct != null && lastPct != null) {
        if (pct >= lastPct) pctUp = pct - lastPct;
        else if (lastPct > 90 && pct < 10) pctUp = 100 - lastPct + pct;        // levelled up
      }
      if (bar != null) lastBar = bar;
      if (pct != null) lastPct = pct;

      const read = fresh.filter(l => l[1] === "ok");
      if (read.length || gained > 0) activity();
      if (!run.running) return;
      if (!run.startedAt) run.startedAt = new Date(clock()).toISOString();
      if (bar != null) { run.sawExp = true; run.barExp += gained; run.pctGained = (run.pctGained || 0) + pctUp; }
      for (const [t, , kind, value, qty, tab, name, unnamedId, partys] of read) {
        if (unnamedId) run.counted.add(unnamedId);
        // the last few pickups, for the Live screen
        run.recent.unshift({ n: ++run.picks, kind: kind === "meso" ? "meso" : kind === "item" ? "item" : "exp", value: value, qty: qty || 1, name: name || "Unrecognised item" });
        if (run.recent.length > 8) run.recent.pop();
        if (kind === "meso") run.mesos += value;
        else if (kind === "exp") {
          run.sawExp = true; run.feedExp += value;
          if (!partys) { run.killExp += value; run.kills += 1; }          // a yellow line is a party member's kill: its EXP counts, the kill does not
          if (loot) loot.exp(value, !partys, map.name, mobsHere());
        }
        else if (kind === "bonus") { run.sawExp = true; run.feedExp += value; if (loot) loot.bonus(); }
        else if (kind === "item") {
          const n = qty || 1, key = name || "Unrecognised (" + (tab || "?") + ")";
          const item = run.items.get(key) || { name: key, qty: 0, unknown: !name, lastT: 0, tab: tab || "" };
          item.qty += n; item.lastT = run.durationS; run.items.set(key, item); run.pickedUp += n;
          if (loot && name) loot.item(name, n, map.name, mobsHere());
        }
      }
    }

    let notice = "", noticeUntil = 0;          // a short green message, in the pop-out too

    // one message from the second reader. Potion use arrives as a running total per slot and item: only the increase since last time is added.
    function hud(m) {
      advance();
      let said = "";
      // the reader saw the quickslot panel has this many rows: keep it, so unticking auto-detect starts from there
      if (m.rows === 2 || m.rows === 3) {
        settings = cleanSettings({ ...settings, slotRows: m.rows });
        store(SETTINGS_KEY, settings);
        said = notice = `✓ Detected ${m.rows} consumable rows`;
        noticeUntil = clock() + 6000;
      }
      if (m.map) map = { name: text(m.map.name, 80), location: text(m.map.location, 80), located: m.map.located !== false };
      if (m.monsters !== undefined) {
        monsters = m.monsters;
        for (const mob of (monsters && monsters.mobs) || []) for (const d of mob.drops) prices.set(d.item, { npc: d.npc, market: d.market, shop: d.shop });
      }
      if (!Array.isArray(m.slots)) return said;
      hudSlots = m.slots;
      for (const s of m.slots) {
        for (const [item, total] of Object.entries(s.used || {})) {
          const k = s.slot + "|" + item, n = total - (usedBefore.get(k) || 0);
          usedBefore.set(k, total);
          if (n <= 0) continue;
          activity();
          if (!run.running) continue;
          const p = run.potions.get(k) || { slot: s.slot, key: s.key, item, used: 0 };
          p.used += n;
          run.potions.set(k, p);
        }
      }
      return said;
    }
    function unrecognised(u) {
      unnamed.set(u.id, { id: u.id, tab: u.tab, qty: u.qty, raw: text(u.raw, 80), width: u.width, height: u.height, rgb: u.rgb });
      while (unnamed.size > 12) unnamed.delete(unnamed.keys().next().value);
    }
    /** The player says what an unnamed pickup was. Every waiting line that read the same moves with it, and later ones are named by themselves. */
    function nameItem(id, given) {
      const entry = unnamed.get(id), name = text(given, 80).trim();
      if (!entry || !name) return 0;
      const key = entry.raw.toLowerCase().replace(/[^a-z0-9]/g, ""), same = e => e.id === id || (key.length >= 4 && e.raw === entry.raw && e.tab === entry.tab);
      if (key.length >= 4) { aliases[entry.raw] = name; store("meso_aliases", aliases); }
      let moved = 0;
      for (const e of [...unnamed.values()].filter(same)) {
        unnamed.delete(e.id);
        if (!run.counted.delete(e.id)) continue;               // picked up while paused: it was never in the totals
        const from = "Unrecognised (" + (e.tab || "?") + ")", old = run.items.get(from);
        if (!old) continue;
        const n = Math.min(e.qty, old.qty);
        old.qty -= n;
        if (old.qty <= 0) run.items.delete(from);
        const item = run.items.get(name) || { name, qty: 0, unknown: false, lastT: old.lastT, tab: e.tab || "" };
        item.qty += n; run.items.set(name, item); moved += n;
      }
      return moved;
    }
    function setPrices(rows) { for (const [name, p] of Object.entries(rows || {})) prices.set(name, p); }
    /** item names that need a price and have not been asked for */
    function needPrices() {
      const names = [...[...run.items.values()].filter(i => !i.unknown).map(i => i.name), ...(hudSlots || []).map(s => s.item).filter(Boolean)];
      const fresh = names.filter(n => !prices.has(n) && !asked.has(n));
      fresh.forEach(n => asked.add(n));
      return fresh;
    }

    function monstersView() {
      if (!monsters) return null;
      const picked = new Set([...run.items.keys()]);
      return { map: monsters.map, levels: monsters.levels, known: monsters.known, mobs: monsters.mobs.map(m => ({ name: m.name, level: m.level, count: m.count,
        drops: m.drops.map(d => {
          const value = itemValue(prices.get(d.item) || d, settings.monsterPriceMode);
          return { item: d.item, rate: d.rate, measured: d.measured, value, high: settings.highValue > 0 && value != null && value >= settings.highValue, picked: picked.has(d.item) };
        }) })) };
    }

    // the Competitive layout's extra figures
    const WINDOW_S = 300;
    function pace(e) {
      const points = [{ t: 0, exp: 0 }, ...run.samples.filter(s => s.exp != null), ...(e != null ? [{ t: run.durationS, exp: e }] : [])];
      let last = null, best = null;
      for (let j = 1, i = 0; e != null && j < points.length; j++) {
        while (i + 1 < j && points[j].t - points[i + 1].t >= WINDOW_S) i++;
        const span = points[j].t - points[i].t;
        if (span < WINDOW_S) continue;
        last = Math.round((points[j].exp - points[i].exp) * 3600 / span);
        if (best === null || last > best) best = last;
      }
      const expPerKill = run.kills ? run.killExp / run.kills : null;
      // the whole level's EXP, from the bar and its percentage (not trusted near 0%, where a rounding step is large)
      const expToLevel = game.expBar > 0 && game.expPct > 0.5 ? Math.max(0, Math.round(game.expBar * 100 / game.expPct - game.expBar)) : null;
      return { last5ExpPerHour: last, best5ExpPerHour: best, expPerKill, mesosPerKill: run.kills ? run.mesos / run.kills : null, expToLevel,
        killsToLevel: expToLevel != null && expPerKill > 0 ? Math.ceil(expToLevel / expPerKill) : null };
    }

    function view() {
      advance();
      const e = expTotal(), $ = money();
      const pctPerHour = run.pctGained != null && run.durationS >= MIN_RATE_S ? run.pctGained * 3600 / run.durationS : null;
      const toLevel = game.expPct != null && pctPerHour > 0 ? Math.max(0, 100 - game.expPct) / pctPerHour : null;
      return {
        runId: run.id, notice: clock() < noticeUntil ? notice : "", recent: run.recent.slice(), pickupCategories: settings.pickupCategories, status: { ...status }, capturing, running: run.running, autoPaused: run.autoPaused, autoResume: settings.autoResume, runLabel: run.label || map.name, durationS: Math.floor(run.durationS),
        map: { ...map }, monsters: monstersView(),
        game: { ...game },
        exp: { total: e, perHour: rate(e), pctGained: run.pctGained, pctPerHour, timeToLevelH: toLevel, kills: run.kills, killsPerHour: rate(run.kills), byMob: [...run.mobKills].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])) },
        mesos: { total: run.mesos, perHour: rate(run.mesos) },
        items: { pickedUp: run.pickedUp, perHour: rate(run.pickedUp), valueTotal: $.value, valuePerHour: rate($.value), list: $.items },
        potions: $.potions && { slots: $.potions, costTotal: $.cost, costPerHour: rate($.cost), unrecognised: hudSlots.filter(s => s.unrecognised).map(s => s.key) },
        theoretical: { grossPerHour: rate($.gross), netPerHour: rate($.net) },
        samples: run.samples.slice(),
        pace: pace(e),
        unnamed: [...unnamed.values()],
      };
    }

    function record() {
      const e = expTotal(), $ = money();
      return { id: run.id, startedAt: run.startedAt || new Date(clock()).toISOString(), endedAt: new Date(clock()).toISOString(), durationS: Math.round(run.durationS),
        label: run.label || mainMap(), map: mainMap(), note: "", itemValue: $.value, potionCost: $.cost, net: $.net, netPerHour: rate($.net),
        potions: ($.potions || []).filter(p => p.used > 0).map(p => ({ name: p.name, used: p.used, cost: p.cost })), exp: e, expPerHour: rate(e), pctPerHour: run.pctGained != null && run.durationS >= MIN_RATE_S ? run.pctGained * 3600 / run.durationS : null,
        kills: run.kills, mobKills: Object.fromEntries(run.mobKills), mesos: run.mesos, mesosPerHour: rate(run.mesos), itemsCount: run.pickedUp,
        items: $.items.map(i => ({ name: i.name, qty: i.qty, value: i.valueTotal })).sort((a, b) => b.qty - a.qty), samples: run.samples.slice() };
    }

    const writeRuns = () => { sortRuns(); runs = runs.slice(0, MAX_RUNS); return store(RUNS_KEY, runs); };
    // saving the same run again updates it instead of making a copy
    function keep(r) {
      const old = runs.find(x => x.id === r.id);
      if (old) { r.note = old.note; r.label = r.label || old.label; }
      runs = runs.filter(x => x.id !== r.id).concat(r);
      return writeRuns();
    }

    // a run that was still going when the tab closed
    const left = cleanRun(load(CURRENT_KEY, null));
    let recovered = false;
    if (left && !runs.some(r => r.id === left.id)) { left.note = "Recovered: the tab closed before this run was saved."; recovered = keep(left); }
    store(CURRENT_KEY, null);

    return {
      recovered,
      settings: () => clone(settings),
      setSetting(key, value) {
        const next = { ...settings, [key]: value };
        if (key === "layout" && LAYOUTS.includes(value) && (value === "casual") !== (settings.layout === "casual")) {
          next.overlayOther = Object.fromEntries(OVERLAY_KEYS.map(k => [k, settings[k]]));
          Object.assign(next, settings.overlayOther || (value === "casual" ? CASUAL_OVERLAY : Object.fromEntries(OVERLAY_KEYS.map(k => [k, DEFAULTS[k]]))));
        }
        settings = cleanSettings(next);
        store(SETTINGS_KEY, settings);
      },
      runs: () => clone(runs),
      setStatus(phase, message) { advance(); status = { phase, message }; },
      setCapturing(on) { advance(); capturing = on; if (on) { run.lastActivity = clock(); lastBar = lastPct = null; } },
      /** the EXP table has arrived: from here on kills are sorted by monster */
      useLoot(make) {
        loot = make({
          count: (name, n) => run.mobKills.set(name, (run.mobKills.get(name) || 0) + n),
          valueOf: item => { const p = prices.get(item); return p ? p.market ?? p.npc ?? 0 : 0; },
        });
        return loot;
      },
      feed, view, hud, setPrices, needPrices, unrecognised, nameItem,
      skipUnnamed(id) { unnamed.delete(id); },
      aliases: () => ({ ...aliases }),
      newReader() { seenLines = 0; unnamed.clear(); run.counted.clear(); },        // the line numbers start again with it
      counted: () => seenLines,                                     // pickup lines taken in so far
      hudSettings: () => ({ slotRows: settings.slotRows, autoRows: settings.autoRows, rateSources: RATE_SOURCES[settings.rateSources] }),
      toggle() { advance(); run.running = !run.running; run.autoPaused = false; run.lastActivity = run.pausedAt = clock(); },
      reset() { newRun(run.label); unnamed.clear(); if (loot) loot.newRun(); store(CURRENT_KEY, null); },
      setRunLabel(label) { run.label = text(label, 80); },
      /** -> the saved run, or a string saying why not */
      saveRun() {
        advance();
        if (!hasData()) return "Nothing to save yet.";
        const r = record();
        if (!keep(r)) return "Could not save: this browser's storage is full or blocked.";
        return clone(r);
      },
      /** on page close */
      stash() { advance(); if (hasData()) store(CURRENT_KEY, record()); },
      updateRun(id, changes) {
        const r = runs.find(x => x.id === id);
        if (!r) return;
        if (typeof changes.label === "string") r.label = text(changes.label, 80);
        if (typeof changes.note === "string") r.note = text(changes.note, 1000);
        writeRuns();
      },
      deleteRun(id) { runs = runs.filter(x => x.id !== id); writeRuns(); },
      clearRuns() { runs = []; writeRuns(); },
      exportRuns: () => JSON.stringify({ app: "meso-tracker", version: 1, runs }, null, 1),
      /** -> a message for the user */
      importRuns(fileText) {
        let data;
        try { data = JSON.parse(fileText); } catch (e) { return "That file is not a Meso Tracker export."; }
        const list = (Array.isArray(data) ? data : data && Array.isArray(data.runs) ? data.runs : []).map(cleanRun).filter(Boolean);
        if (!list.length) return "No runs found in that file.";
        const have = new Set(runs.map(r => r.id)), added = list.filter(r => !have.has(r.id) && have.add(r.id));
        runs = runs.concat(added);
        if (!writeRuns()) return "Could not save: this browser's storage is full or blocked.";
        return added.length ? "Imported " + added.length + (added.length === 1 ? " run." : " runs.") : "Those runs are already here.";
      },
      runCsv(id, kind) {
        const r = runs.find(x => x.id === id);
        if (!r) return null;
        if (kind === "items") return csv([["Item", "Quantity", "Value"], ...r.items.map(i => [i.name, i.qty, i.value])]);
        return csv([["Seconds", "EXP", "Mesos", "Items", "EXP per hour", "Mesos per hour"], ...r.samples.map(p => [p.t, p.exp, p.mesos, p.items, p.expPerHour, p.mesosPerHour])]);
      },
    };
  }

  root.MesoModel = { create };
})(typeof window !== "undefined" ? window : globalThis);
