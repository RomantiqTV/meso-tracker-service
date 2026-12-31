// Which monsters you killed, and (with Discord connected) the rare loot log. The rules are the Windows app's (loot_share.py):
// a monster is only counted when it is certain. Your own kill (a white EXP line) counts when its EXP matches exactly one monster on the map, three times.
// In a party the value is a share: a map with one kind of monster counts straight away; a mixed map is worked out from the gap between a full share and
// a floor share, in two separate blocks of lines. Nothing is sent unless Discord is connected and sharing is on.
(function (root) {
  "use strict";
  const CONFIRM = 3, BLOCK = 60, FIT_MIN = 3, FIT_COVER = 0.85, FIT_KEEP = 0.9, SEND_PCT = 1.0;
  const PARTY_QUIET_MS = 600000, SETTLE_MS = 10000, SEND_EVERY_MS = 30000, BACKOFF_MS = 1800000;

  const baseMob = name => String(name || "").replace(/(\s*\([^)]*\))+\s*$/, "").trim().toLowerCase();
  const round = x => Math.max(1, Math.floor(x + 0.5 + 1e-9));
  const bump = (map, key, n) => map.set(key, (map.get(key) || 0) + n);
  const newId = () => Array.from(root.crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join("");

  // white / yellow: Map(EXP value -> lines) of your / your partners' kills; species {name: base EXP} -> Map(name -> how many of your lines were it)
  function partyFit(white, yellow, species) {
    let total = 0;
    for (const seen of [white, yellow]) for (const c of seen.values()) total += c;
    const names = Object.keys(species), fits = [];
    for (let i = 20; i <= 1000; i += 2) {
      const f = i / 1000, low = {}, full = {};
      for (const n of names) { low[n] = round(species[n] * 0.8 * f); full[n] = round(species[n] * (0.8 * f + 0.2)); }
      const values = new Set([...Object.values(low), ...Object.values(full)]);
      let score = 0;
      for (const seen of [white, yellow]) for (const [v, c] of seen) if (values.has(v)) score += c;
      const anchored = names.some(n => (white.get(full[n]) || 0) >= FIT_MIN && (yellow.get(low[n]) || 0) >= FIT_MIN);
      const uses = new Map();
      for (const n of names) bump(uses, full[n], 1);
      fits.push({ score, anchored, at: new Map(names.filter(n => uses.get(full[n]) === 1).map(n => [full[n], n])) });
    }
    const out = new Map(), best = Math.max(...fits.map(f => f.score));
    if (!total || best < FIT_COVER * total) return out;
    const top = fits.filter(f => f.score >= best * FIT_KEEP);
    if (!top.some(f => f.anchored && f.score >= best * 0.99)) return out;
    for (const [v, c] of white) {
      const found = new Set(top.map(f => f.at.get(v)));
      if (c >= FIT_MIN && found.size === 1 && !found.has(undefined)) bump(out, [...found][0], c);
    }
    return out;
  }

  // opts: exp {name: EXP}; now() in ms; valueOf(item) -> mesos; count(name, n) = n more of your kills were that monster
  function create(opts) {
    const now = opts.now || (() => Date.now());
    const known = new Map(Object.entries(opts.exp || {}).map(([k, v]) => [k.toLowerCase(), [k, v]]));
    const matches = new Map(), blocks = new Map(), fitted = new Map(), held = new Map();
    let partyAt = null, waiting = [], drops = [], kills = new Map(), batch = null, species = new Set();
    const sent = new Set();
    let floor = null, lastSent = -1e12, blockedUntil = -1e12, busy = false;

    const inParty = () => partyAt !== null && now() - partyAt < PARTY_QUIET_MS;
    function counted(name, n) {
      bump(kills, name, n);
      if (!sent.has(name)) species.add(name);
      opts.count(name, n);
    }
    function partyLine(map, mobs, amount, mine) {
      const here = [...new Set(mobs.map(m => baseMob(m.name)))].filter(Boolean);
      if (here.length < 2 || !Number.isInteger(amount)) return;
      const block = blocks.get(map) || { white: new Map(), yellow: new Map(), n: 0 };
      blocks.set(map, block);
      bump(mine ? block.white : block.yellow, amount, 1);
      if (++block.n < BLOCK) return;
      blocks.delete(map);
      const table = {};
      for (const m of here) if (known.has(m)) table[known.get(m)[0]] = known.get(m)[1];
      for (const [name, n] of partyFit(block.white, block.yellow, table)) {
        const key = map + "|" + name;
        bump(fitted, key, 1); bump(held, key, n);
        if (fitted.get(key) >= 2) { counted(name, held.get(key)); held.delete(key); }
      }
    }
    function identify(mobs, amount, party) {
      const here = [...new Set(mobs.map(m => baseMob(m.name)))].filter(Boolean);
      const hit = party ? (here.length === 1 ? here : []) : here.filter(m => known.has(m) && known.get(m)[1] === amount);
      return hit.length === 1 && known.has(hit[0]) ? known.get(hit[0])[0] : null;
    }

    return {
      /** an EXP line. mine = white (your own kill) */
      exp(amount, mine, map, mobs) {
        if (!mine) { partyAt = now(); partyLine(map, mobs, amount, false); return; }
        const party = inParty();
        if (party) partyLine(map, mobs, amount, true);
        const name = identify(mobs, amount, party);
        if (!name) return;
        const key = map + "|" + name;
        bump(matches, key, 1);
        const n = matches.get(key);
        if (n === CONFIRM) counted(name, CONFIRM); else if (n > CONFIRM) counted(name, 1);
      },
      bonus() { partyAt = now(); },
      item(name, qty, map, mobs) { waiting.push({ at: now(), name, qty, map, mobs }); },
      /** a new run: confirmations start again (what is waiting to be sent stays) */
      newRun() { matches.clear(); blocks.clear(); fitted.clear(); held.clear(); },
      clear() { waiting = []; drops = []; kills = new Map(); batch = null; species = new Set(); sent.clear(); },
      /** post(body) -> Promise of the server's answer; sharing = Discord connected and the setting on. Safe to call often. */
      tick(sharing, post) {
        if (!sharing) { waiting = []; drops = []; kills = new Map(); batch = null; species = new Set(); return; }
        const t = now();
        const ripe = waiting.filter(w => t - w.at >= SETTLE_MS);
        waiting = waiting.filter(w => t - w.at < SETTLE_MS);
        for (const w of ripe) {
          const want = w.name.toLowerCase(), value = opts.valueOf(w.name) || 0, droppers = new Set();
          let rate = 0;
          for (const m of w.mobs) for (const d of m.drops || []) {
            if (String(d.item).toLowerCase() !== want) continue;
            droppers.add(baseMob(m.name));
            if (d.rate > rate) rate = d.rate;
          }
          if (!(value || rate) || (floor !== null && value < floor && !(rate > 0 && rate <= SEND_PCT))) continue;
          const only = droppers.size === 1 ? known.get([...droppers][0]) : null;
          drops.push({ name: w.name, qty: w.qty, value, rate, map: w.map, mob: only ? only[0] : "" });
        }
        if (busy || t < blockedUntil || t - lastSent < SEND_EVERY_MS || !(drops.length || species.size || kills.size || batch)) return;
        if (!batch && kills.size) { batch = { id: newId(), kills: Object.fromEntries(kills) }; kills = new Map(); }
        const names = [...species].sort(), sending = batch;
        let taking = drops.slice(0, 10);
        lastSent = t; busy = true;
        (async () => {
          try {
            if (taking.length && floor === null) {          // learn the threshold first, so nothing that is not rare leaves the computer
              floor = Number((await post({ drops: [], species: [] })).min_value) || 0;
            }
            const rare = taking.filter(d => d.value >= floor || (d.rate > 0 && d.rate <= SEND_PCT));
            const body = { drops: rare, species: names };
            if (sending) { body.batch = sending.id; body.kills = sending.kills; }
            const res = await post(body);
            if (res.linked === false) blockedUntil = now() + BACKOFF_MS;
            if (typeof res.min_value === "number" && res.min_value >= 0) floor = res.min_value;
            drops = drops.slice(taking.length);
            if (batch === sending) batch = null;
            for (const n of names) { sent.add(n); species.delete(n); }
          } catch (e) {
            if (e && (e.status === 404 || e.status === 503)) blockedUntil = now() + BACKOFF_MS;
          } finally { busy = false; }
        })();
      },
    };
  }

  root.MesoLoot = { create, partyFit, baseMob };
  if (typeof module !== "undefined" && module.exports) module.exports = root.MesoLoot;
})(typeof self !== "undefined" ? self : globalThis);
