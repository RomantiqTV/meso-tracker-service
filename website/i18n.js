// The homepage in several languages. English is the page itself; the others come from i18n/<code>.json and replace the
// text of every [data-i18n] element. The overlay mock-ups and screenshots stay in English because the app is English.
(function () {
  "use strict";
  const LANGS = [["en", "English"], ["ms", "Bahasa Melayu"], ["th", "ไทย"], ["ko", "한국어"], ["ja", "日本語"],
    ["zh-Hant", "繁體中文"], ["pt-BR", "Português (BR)"], ["ru", "Русский"]];
  const ENGLISH = {
    subscribe: "Subscribe for {price}",
    opening: "Opening secure checkout...",
    checkout_failed: "Couldn't start checkout. Please try again in a moment.",
    sending: "Sending your key...",
    bad_email: "Please enter a valid email address.",
    sent: "Check your inbox: we sent your licence key to {email}. Install the app, log in with that email and key, and your {days} free days begin. (Not there? Look in spam.)",
    key_sent: "Key sent",
    trial_failed: "Couldn't start your trial. Please try again in a moment.",
    note: "",
    title: document.title,
    trial_button: "Start my free trial",
  };
  let strings = ENGLISH, wanted = "en";
  const originals = new Map();
  document.querySelectorAll("[data-i18n]").forEach((el) => originals.set(el, el.innerHTML));

  const known = (code) => LANGS.some(([c]) => c === code);
  const fromBrowser = (tag) => {
    if (/^zh-(tw|hk|mo|hant)/i.test(tag)) return "zh-Hant";
    const base = tag.split("-")[0].toLowerCase();
    if (base === "pt") return "pt-BR";
    return known(base) ? base : null;
  };
  function first() {
    const asked = new URLSearchParams(location.search).get("lang");
    if (known(asked)) return asked;
    try { const kept = localStorage.getItem("meso_lang"); if (known(kept)) return kept; } catch (e) {}
    for (const tag of navigator.languages || [navigator.language || "en"]) { const c = fromBrowser(tag); if (c) return c; }
    return "en";
  }

  function note(text) {
    let el = document.querySelector(".lang-note");
    if (!el) {
      const after = document.querySelector(".hero-facts");
      if (!after) return;
      el = document.createElement("p");
      el.className = "lang-note";
      after.after(el);
    }
    el.textContent = text;
    el.hidden = !text;
  }

  function show(code, data) {
    originals.forEach((english, el) => {
      const html = (data && data.html[el.dataset.i18n]) || english;
      if (el.innerHTML !== html) el.innerHTML = html;
    });
    strings = data ? Object.assign({}, ENGLISH, { trial_button: data.html["start-my-free-trial"] }, data.text) : ENGLISH;
    document.documentElement.lang = code;
    document.title = strings.title;
    note(strings.note);
    document.dispatchEvent(new Event("meso-lang"));
  }

  async function set(code) {
    wanted = code;
    if (code === "en") return show("en", null);
    try {
      const res = await fetch("i18n/" + code + ".json?v=1");
      if (!res.ok) throw new Error(res.status);
      const data = await res.json();
      if (wanted === code) show(code, data);                // a later choice wins over a slow download
    } catch (e) { console.warn("language not loaded", code, e); }
  }

  window.MesoI18n = {
    t: (key, values) => (strings[key] || "").replace(/\{(\w+)\}/g, (m, name) => (values && name in values ? values[name] : m)),
  };

  const start = first();
  // a globe and the language's short name, with the real list laid invisibly over it
  const links = document.querySelector("nav .nav-links");
  if (links) {
    const box = document.createElement("span"), face = document.createElement("span"), pick = document.createElement("select");
    box.className = "lang-pick";
    face.setAttribute("aria-hidden", "true");
    pick.setAttribute("aria-label", "Language");
    for (const [code, name] of LANGS) pick.add(new Option(name, code, false, code === start));
    const label = () => { face.textContent = "\u{1F310} " + pick.value.slice(0, 2).toUpperCase(); };
    pick.addEventListener("change", () => {
      try { localStorage.setItem("meso_lang", pick.value); } catch (e) {}
      label();
      set(pick.value);
    });
    label();
    box.append(face, pick);
    // the top bar has no room for it on a narrower window: it sits in the bottom corner there
    const narrow = window.matchMedia("(max-width: 1100px)");
    const place = () => (narrow.matches ? document.body.appendChild(box) : links.insertBefore(box, links.querySelector(".btn")));
    narrow.addEventListener("change", place);
    place();
  }
  if (start !== "en") set(start);
})();
