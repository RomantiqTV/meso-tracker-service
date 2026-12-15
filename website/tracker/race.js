// "Race your best": the Live screen. Compares the run in progress with the best saved run on the same map, and draws the level track, the two
// charts, the loot list and the latest pickups. ui.js calls update() each time it draws, and chart() when there is a new sample.
(function (root) {
  "use strict";
  const MIN_RUN_S = 180;          // a shorter saved run is too lucky or unlucky to be worth racing
  const num = v => typeof v === "number" && isFinite(v);
  const whole = v => Math.round(v).toLocaleString("en-AU");
  const short = v => (v >= 1e6 ? (v / 1e6).toFixed(1) + "m" : v >= 1000 ? (v / 1000).toFixed(1) + "k" : String(Math.round(v)));
  const $ = id => document.getElementById(id);
  const say = (el, s) => { if (el.textContent !== s) el.textContent = s; };
  const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

  // Latest pickups: every row has a picture for its kind of item. TYPES = the detailed kinds (label, accent, deep tint); GENERAL = MapleStory's own
  // tabs in the order categories.json numbers them, each with the picture and colour it borrows.
  const TYPES = {
    mesos: ["Meso", "#f5c147"], exp: ["EXP", "#63b3ff"], sword: ["Sword / dagger", "#8fb6e8"], staff: ["Staff / wand", "#b58cf5"],
    throw: ["Claw / throwing star", "#7fd3d0"], bow: ["Bow / crossbow / arrow", "#a9d86e"], heavy: ["Axe / mace / polearm", "#f0906b"], armour: ["Armour", "#b9c4d6"],
    jewel: ["Accessory", "#5fe0a0"], potion: ["Potion / buff", "#6fb8ff"], food: ["Food", "#ff9d6a"], scroll: ["Scroll", "#ff7a86"], box: ["Box / coupon / other", "#d9a76c"],
    ore: ["Ore / gem", "#e58bd4"], trophy: ["Monster drop", "#7fe07a"], material: ["Material / quest item", "#cfbf8f"], chair: ["Chair / setup", "#ffb4a2"],
    cash: ["Cash Shop item", "#ffd25a"], cosmetic: ["Cosmetic", "#ff8fd0"],
  };
  const GENERAL = [["Equipment", "sword"], ["Use", "potion"], ["Etc", "trophy"], ["Setup", "chair"], ["Cash Shop", "cash"], ["Cosmetic", "cosmetic"]];
  const ONE_WORD = ["chair", "cash", "cosmetic"];          // the tab already says it
  const nameKey = name => String(name).toLowerCase().replace(/[^a-z0-9]/g, "");
  let categories = {}, categoriesVersion = 0;
  function setCategories(map) { categories = map && typeof map === "object" ? map : {}; categoriesVersion++; }
  /** what a pickup is drawn as: {art, accent, labels}; art is null for an item that isn't in the list */
  function kindOf(p, mode) {
    if (p.kind !== "item") { const art = p.kind === "exp" ? "exp" : "mesos"; return { art, accent: TYPES[art][1], labels: [TYPES[art][0]] }; }
    const code = categories[nameKey(p.name)];
    const tab = code ? GENERAL[+code[0]] : null, type = code ? code.slice(1) : null;
    if (!tab || !TYPES[type]) return { art: null, accent: "#9aa6c0", labels: ["Item"] };
    if (mode === "maple") return { art: tab[1], accent: TYPES[tab[1]][1], labels: [tab[0]] };
    return { art: type, accent: TYPES[type][1], labels: ONE_WORD.includes(type) ? [tab[0]] : [tab[0], TYPES[type][0]] };
  }

  // item pictures, fetched after sign-in: {name in lower case letters and digits: base64 PNG}
  let pictures = {}, picturesVersion = 0;
  function setPictures(map) { pictures = map && typeof map === "object" ? map : {}; picturesVersion++; }
  /** the item's picture, or a tile with its first letter */
  function icon(name) {
    const box = make("span", "rs-icon");
    box.setAttribute("aria-hidden", "true");
    const data = pictures[String(name).toLowerCase().replace(/[^a-z0-9]/g, "")];
    if (typeof data === "string") {
      const img = make("img");
      img.src = "data:image/png;base64," + data;
      img.alt = "";
      box.append(img);
      box.classList.add("has-picture");
    } else box.textContent = (String(name).match(/[A-Za-z]/) || ["?"])[0].toUpperCase();
    return box;
  }

  /** the saved run with the highest value of `field` on this map, or null */
  function best(runs, view, field) {
    const map = view.map && view.map.name;
    if (!map) return null;
    let top = null;
    for (const r of runs) if (r.id !== view.runId && r.map === map && r.durationS >= MIN_RUN_S && num(r[field]) && r[field] > 0 && (!top || r[field] > top[field])) top = r;
    return top;
  }
  /** where that run stood after the same time: its rate so far, or its final rate once it is over */
  function rateAt(run, seconds, field) {
    if (seconds >= run.durationS) return run[field];
    let v = null;
    for (const s of run.samples || []) { if (s.t > seconds) break; if (num(s[field])) v = s[field]; }
    return v;
  }

  function lane(kind, ghost, now, seconds, field) {
    const box = $("race-lane-" + kind), chip = $("race-" + kind + "-delta"), line = $("race-" + kind + "-best");
    const then = ghost && num(now) ? rateAt(ghost, seconds, field) : null;
    chip.hidden = then === null;
    const d = then === null ? null : now - then;
    if (d !== null) {
      const pct = then > 0 ? Math.abs(d) / then * 100 : 0, sign = d >= 0 ? "+" : "−";
      say(chip, (d >= 0 ? "▲ " : "▼ ") + sign + whole(Math.abs(d)) + " / hr  " + sign + pct.toFixed(1) + "% " + (d >= 0 ? "ahead" : "behind"));
    }
    box.classList.toggle("is-behind", d !== null && d < 0);
    say(line, ghost ? "Best here: " + whole(ghost[field]) + "/hr" : "No saved run to race yet");
    return d;
  }

  const place = (el, pct, text) => { el.hidden = false; el.style.left = pct.toFixed(2) + "%"; if (text != null) say(el, text); };

  function track(view, ghost, ahead) {
    const exp = view.exp || {}, game = view.game || {}, seconds = view.durationS || 0;
    const gain = $("race-gain"), mark = $("race-ghost"), pin = $("race-pin"), callout = $("race-callout"), pill = $("race-pill");
    const startLabel = $("race-scale-start"), ghostLabel = $("race-scale-ghost");
    const now = num(game.expPct) ? Math.max(0, Math.min(100, game.expPct)) : null;
    const gained = num(exp.pctGained) ? exp.pctGained : null;
    const start = now !== null && gained !== null ? Math.max(0, now - gained) : null;          // 0 after a level up
    say($("race-left"), now === null ? "" : (100 - now).toFixed(2) + "% to go");
    callout.hidden = pin.hidden = now === null;
    if (now !== null) {
      say($("race-pct"), now.toFixed(2) + "%");
      callout.style.left = Math.max(17, Math.min(80, now)) + "%";
      pin.style.left = now.toFixed(2) + "%";
    }
    pill.hidden = ahead === null;
    if (ahead !== null) { say(pill, ahead >= 0 ? "▲ Ahead of your best" : "▼ Behind your best"); pill.classList.toggle("is-behind", ahead < 0); }
    gain.hidden = start === null || now - start <= 0;
    if (!gain.hidden) { gain.style.left = start.toFixed(2) + "%"; gain.style.width = (now - start).toFixed(2) + "%"; }
    // where your best run's pace would have put you by now
    const pace = ghost && num(ghost.pctPerHour) && start !== null && gained <= now ? start + ghost.pctPerHour * seconds / 3600 : null;
    mark.hidden = pace === null || pace > 100;
    if (!mark.hidden) mark.style.left = pace.toFixed(2) + "%";
    // the labels under the track, only where they have room
    startLabel.hidden = ghostLabel.hidden = true;
    const showStart = !gain.hidden && start > 8 && start < 90;
    if (showStart) place(startLabel, start, "Session start " + start.toFixed(1) + "%");
    if (!mark.hidden && pace > 10 && pace < 88 && (!showStart || Math.abs(pace - start) > 17)) place(ghostLabel, pace, "Best pace " + pace.toFixed(1) + "%");
  }

  // what was on screen last time, so only what has just happened animates
  let counts = null, newest = null;

  function loot(items) {
    const all = (items && items.list) || [];
    const top = all.slice().sort((a, b) => (b.valueTotal || 0) - (a.valueTotal || 0) || b.qty - a.qty).slice(0, 5);
    const total = items && num(items.valueTotal) ? items.valueTotal : null;
    say($("race-loot-meta"), all.length ? all.length + (all.length === 1 ? " item" : " items") + (total === null ? "" : " · total " + whole(total)) : "");
    const box = $("race-loot"), key = picturesVersion + JSON.stringify(top.map(i => [i.name, i.qty, i.valueTotal]));
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    const most = Math.max(1, ...top.map(i => i.valueTotal || 0));
    box.replaceChildren(...top.map((i, n) => {
      const row = make("li", n === 0 && i.valueTotal ? "is-top" : "");
      if (counts && i.qty > (counts.get(i.name) || 0)) row.classList.add("is-new");
      const bar = make("span", "rs-bar"), fill = make("span");
      fill.style.width = Math.max(2, (i.valueTotal || 0) / most * 100) + "%";
      bar.append(fill);
      row.append(icon(i.name), make("span", "rs-name", i.name), make("span", "rs-qty", "x" + whole(i.qty)), bar,
        make("strong", "", num(i.valueTotal) ? whole(i.valueTotal) : "–"));
      return row;
    }));
    counts = new Map(all.map(i => [i.name, i.qty]));
    if (!top.length) box.append(make("li", "rs-empty", "Items you pick up are listed here, most valuable first."));
  }

  function feed(recent, mode) {
    const list = (recent || []).slice(0, 6), box = $("race-feed"), key = picturesVersion + ":" + categoriesVersion + ":" + mode + ":" + list.map(p => p.n).join();
    if (box.dataset.key !== key) {
      box.dataset.key = key;
      box.replaceChildren(...list.map(p => {
        const k = kindOf(p, mode);
        const row = make("li", "is-" + p.kind + (newest !== null && p.n > newest ? " is-new" : ""));
        row.style.setProperty("--acc", k.accent);
        const text = p.kind === "item" ? p.name + (p.qty > 1 ? " x" + p.qty : "") : "+" + whole(p.value) + (p.kind === "exp" ? " EXP" : " mesos");
        const what = make("span", "rs-what"), sub = make("span", "rs-cat");
        k.labels.forEach((label, n) => { if (n) sub.append(make("i", "", "·")); sub.append(make("span", "", label)); });
        what.append(make("span", "rs-pick", text), sub);
        if (k.art) {
          const art = make("img", "rs-art");
          art.src = "art/" + k.art + ".webp";
          art.alt = "";
          row.append(art);
        }
        // the circle: the item's own icon; there is no game icon for mesos or EXP
        let dot;
        if (p.kind === "item") dot = icon(p.name);
        else {
          dot = make("span", "rs-icon is-" + p.kind);
          dot.setAttribute("aria-hidden", "true");
          if (p.kind === "exp") dot.textContent = "EXP";
          else { const coins = make("img"); coins.src = "art/mesos.webp"; coins.alt = ""; dot.append(coins); dot.classList.add("has-picture"); }
        }
        row.append(dot, what);
        return row;
      }));
      newest = list.length ? list[0].n : 0;
      if (!list.length) box.append(make("li", "rs-empty", "Pickups appear here as they happen."));
    }
  }

  function update(view, runs) {
    const exp = view.exp || {}, mesos = view.mesos || {}, seconds = view.durationS || 0;
    const map = view.map && view.map.name;
    const layout = document.documentElement.dataset.layout;
    if (layout === "casual" || layout === "gamer") runs = [];          // only Competitive races
    const ghosts = { exp: best(runs, view, "expPerHour"), mesos: best(runs, view, "mesosPerHour") };
    const ahead = lane("exp", ghosts.exp, exp.perHour, seconds, "expPerHour");
    lane("mesos", ghosts.mesos, mesos.perHour, seconds, "mesosPerHour");
    say($("race-map"), map || (view.capturing ? "Reading the map..." : "Ready when you are"));
    say($("race-vs"), ghosts.exp || ghosts.mesos ? "Live vs your best run here" : map ? "First run here: save it, then race it" : "Save a run, then race it");
    track(view, ghosts.exp, ahead);
    loot(view.items);
    feed(view.recent, view.pickupCategories);
    return ghosts;
  }

  const SVG = "http://www.w3.org/2000/svg";
  function shape(parent, tag, attrs, text) {
    const e = document.createElementNS(SVG, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    parent.appendChild(e);
    return e;
  }
  const clock = s => String(Math.floor(s / 3600)).padStart(2, "0") + ":" + String(Math.floor(s % 3600 / 60)).padStart(2, "0");

  /** this run's rate over time, with the best run's dashed behind it and both figures tagged at the right-hand end */
  function chart(box, samples, field, ghost) {
    const pts = (samples || []).filter(s => s && num(s.t) && num(s[field]));
    if (!pts.length) { box.replaceChildren(make("div", "rs-chart-empty", "The race line starts after 15 seconds of tracking.")); return; }
    const w = Math.max(320, Math.round(box.clientWidth || 580)), h = 132, left = 4, right = w - 84, top = 10, bottom = 108;
    const end = Math.max(15, pts[pts.length - 1].t), now = pts[pts.length - 1][field];
    const past = ghost ? (ghost.samples || []).filter(s => num(s.t) && num(s[field]) && s.t <= end) : [];
    const then = ghost ? rateAt(ghost, end, field) : null;
    // the first couple of minutes swing wildly, so they do not set the scale
    const settled = list => (list.length > 12 ? list.slice(8) : list).map(s => s[field]);
    const values = settled(pts).concat(settled(past), then === null ? [] : [then]);
    let lo = Math.min(...values), hi = Math.max(...values);
    const room = Math.max((hi - lo) * 0.3, hi * 0.08, 1);
    lo = Math.max(0, lo - room); hi += room;
    const x = t => left + t / end * (right - left), y = v => bottom - (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) * (bottom - top);
    const line = list => list.map((s, i) => (i ? "L" : "M") + x(s.t).toFixed(1) + "," + y(s[field]).toFixed(1)).join(" ");

    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", (field === "expPerHour" ? "EXP" : "Mesos") + " per hour over this run");
    for (const gy of [22, 65, bottom]) shape(svg, "line", { class: "rs-grid", x1: left, x2: right, y1: gy, y2: gy });
    shape(svg, "path", { class: "rs-area", d: line(pts) + " L" + x(end) + "," + bottom + " L" + x(pts[0].t) + "," + bottom + " Z" });
    if (past.length > 1) shape(svg, "path", { class: "chart-ghost", d: line(past) + (past[past.length - 1].t < end ? " L" + x(end) + "," + y(then).toFixed(1) : "") });
    shape(svg, "path", { class: "rs-line", d: line(pts) });
    shape(svg, "circle", { class: "rs-halo", cx: right, cy: y(now), r: 8 });
    shape(svg, "circle", { class: "rs-dot", cx: right, cy: y(now), r: 4 });
    let nowAt = y(now), thenAt = then === null ? null : y(then);
    if (thenAt !== null && Math.abs(nowAt - thenAt) < 25) {          // keep the two tags from sitting on each other
      const middle = Math.max(top + 14, Math.min(bottom - 14, (nowAt + thenAt) / 2)), up = nowAt <= thenAt ? -1 : 1;
      nowAt = middle + up * 12.5; thenAt = middle - up * 12.5;
    }
    const tag = (at, cls, text) => {
      shape(svg, "rect", { class: cls, x: right + 11, y: at - 11, width: 72, height: 22, rx: 3 });
      shape(svg, "text", { class: cls + "-text", x: right + 47, y: at + 4, "text-anchor": "middle" }, text);
    };
    if (thenAt !== null) tag(thenAt, "rs-then", "Best " + short(then));
    tag(nowAt, "rs-now", whole(now));
    for (const [t, anchor] of [[0, "start"], [end / 3, "middle"], [end * 2 / 3, "middle"], [end, "end"]]) shape(svg, "text", { class: "rs-axis", x: x(t), y: h - 6, "text-anchor": anchor }, clock(t));
    box.replaceChildren(svg);
  }

  root.MesoRace = { setCategories, update, chart, best, rateAt, icon, setPictures, picturesVersion: () => picturesVersion };
})(typeof window !== "undefined" ? window : globalThis);
