// The tracker in the homepage's languages. The scripts keep writing English; this swaps the text as it appears, on the
// page and in the pop-out, using lang/<code>.json (English -> translation, {0} marks a number or name). Item, map and
// monster names are the game's own and stay English. The choice is shared with the homepage (localStorage meso_lang).
(function () {
  "use strict";
  const LANGS = [["en", "English"], ["ms", "Bahasa Melayu"], ["th", "ไทย"], ["ko", "한국어"], ["ja", "日本語"],
    ["zh-Hant", "繁體中文"], ["pt-BR", "Português (BR)"], ["ru", "Русский"]];
  const INLINE = new Set(["B", "STRONG", "A", "BR", "SMALL", "EM"]);
  const ATTRS = ["placeholder", "title", "aria-label"];
  const known = (code) => LANGS.some(([c]) => c === code);
  const flat = (s) => s.replace(/\s+/g, " ").trim();

  let code = "en", dict = new Map(), back = new Map(), patterns = [];
  const texts = new WeakMap(), attrs = new WeakMap(), units = new WeakMap();
  const docs = new Set(), picks = [];

  function fromBrowser(tag) {
    if (/^zh-(tw|hk|mo|hant)/i.test(tag)) return "zh-Hant";
    const base = tag.split("-")[0].toLowerCase();
    if (base === "pt") return "pt-BR";
    return known(base) ? base : null;
  }
  function first() {
    const asked = new URLSearchParams(location.search).get("lang");
    if (known(asked)) { keep(asked); return asked; }
    try { const kept = localStorage.getItem("meso_lang"); if (known(kept)) return kept; } catch (e) {}
    for (const tag of navigator.languages || [navigator.language || "en"]) { const c = fromBrowser(tag); if (c) return c; }
    return "en";
  }
  function keep(c) { try { localStorage.setItem("meso_lang", c); } catch (e) {} }

  function translate(english, depth) {
    const key = flat(english);
    if (!key) return null;
    const exact = dict.get(key);
    if (exact !== undefined) return exact;
    if ((depth || 0) > 1 || key.length > 200) return null;
    for (const [re, out] of patterns) {
      const m = re.exec(key);
      if (m) return out.replace(/\{(\d)\}/g, (all, i) => { const part = m[+i + 1] || ""; return translate(part, (depth || 0) + 1) || part; });
    }
    return null;
  }

  // what the scripts last wrote, in English: either new text, or the English behind our own translation
  function source(record, now) {
    if (record && now === record.out) return record.en;
    return back.get(flat(now)) || now;
  }

  function doText(node) {
    const now = node.nodeValue, record = texts.get(node), en = source(record, now);
    const found = code === "en" ? null : translate(en);
    const out = found === null ? en : en.match(/^\s*/)[0] + found + en.match(/\s*$/)[0];
    if (out !== now) node.nodeValue = out;
    if (out !== en) texts.set(node, { en, out }); else if (record) texts.delete(node);
  }

  function doAttrs(el) {
    for (const name of ATTRS) {
      const now = el.getAttribute(name);
      if (now === null) continue;
      let records = attrs.get(el);
      const en = source(records && records[name], now);
      const found = code === "en" ? null : translate(en);
      const out = found === null ? en : found;
      if (out !== now) el.setAttribute(name, out);
      if (out !== en) { if (!records) attrs.set(el, records = {}); records[name] = { en, out }; }
    }
  }

  // a sentence with bold words or a link in it is translated whole, so its word order can change
  function doUnit(el) {
    const record = units.get(el);
    if (record && el.innerHTML === record.out) {
      const found = code === "en" ? undefined : dict.get(flat(record.en));
      el.innerHTML = found === undefined ? record.en : found;
      record.out = el.innerHTML;
      return true;
    }
    if (code === "en" || !el.firstElementChild) return false;
    for (const child of el.children) if (!INLINE.has(child.tagName) || child.id || child.firstElementChild) return false;
    const en = el.innerHTML, found = dict.get(flat(en));
    if (found === undefined) return false;
    el.innerHTML = found;
    units.set(el, { en, out: el.innerHTML });
    return true;
  }

  function walk(node) {
    if (node.nodeType === 3) return doText(node);
    if (node.nodeType !== 1 && node.nodeType !== 9) return;
    if (node.nodeType === 1) {
      const tag = node.tagName;
      if (tag === "SCRIPT" || tag === "STYLE" || tag === "TEXTAREA" || node.classList.contains("lang-pick")) return;
      doAttrs(node);
      if (doUnit(node)) return;
    }
    for (let child = node.firstChild; child; child = child.nextSibling) walk(child);
  }

  function watch(doc) {
    if (docs.has(doc)) return;
    docs.add(doc);
    new (doc.defaultView || window).MutationObserver((records) => {
      for (const r of records) {
        if (r.type === "characterData") doText(r.target);
        else if (r.type === "attributes") doAttrs(r.target);
        else for (const added of r.addedNodes) walk(added);
      }
    }).observe(doc.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    if (doc.defaultView && doc !== document) doc.defaultView.addEventListener("pagehide", () => docs.delete(doc));
    doc.documentElement.lang = code;
    walk(doc.documentElement);
  }

  function load(next, data) {
    code = next;
    dict = new Map(); back = new Map(); patterns = [];
    for (const [english, out] of Object.entries(data)) {
      dict.set(english, out);
      if (!english.includes("{")) { back.set(flat(out), english); continue; }
      const re = english.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{\d\}/g, "(.+?)").replace(/ +/g, "\\s+");
      patterns.push([new RegExp("^" + re + "$"), out, english.replace(/\{\d\}/g, "").length]);
    }
    patterns.sort((a, b) => b[2] - a[2]);
    for (const doc of docs) { doc.documentElement.lang = code; walk(doc.documentElement); }
  }

  let wanted = "en";
  const cache = { en: {} };
  async function set(next) {
    wanted = next;
    for (const pick of picks) pick.show(next);
    try {
      if (!cache[next]) {
        const res = await fetch("lang/" + next + ".json?v=2");
        if (!res.ok) throw new Error(res.status);
        cache[next] = await res.json();
      }
      if (wanted === next) load(next, cache[next]);        // a later choice wins over a slow download
    } catch (e) { console.warn("language not loaded", next, e); }
  }

  // a globe and the language's short name, with the real list laid invisibly over it
  function picker(extra) {
    const box = document.createElement("span"), face = document.createElement("span"), select = document.createElement("select");
    box.className = "lang-pick " + extra;
    face.setAttribute("aria-hidden", "true");
    select.setAttribute("aria-label", "Language");
    for (const [c, name] of LANGS) select.add(new Option(name, c));
    const show = (c) => { select.value = c; face.textContent = "\u{1F310} " + c.slice(0, 2).toUpperCase(); };
    select.addEventListener("change", () => { keep(select.value); set(select.value); });
    box.append(face, select);
    picks.push({ show });
    return box;
  }

  const login = document.getElementById("login-screen");
  if (login) login.append(picker("lang-login"));
  const tabs = document.querySelector(".header-tabs");
  if (tabs) tabs.after(picker("lang-header"));

  // chosen on the homepage, or in another tab, while this one is open
  window.addEventListener("storage", (e) => { if (e.key === "meso_lang" && known(e.newValue)) set(e.newValue); });

  window.MesoLang = { watch };
  watch(document);
  set(first());
})();
