// Every colour scheme, for the dashboard and the pop-out overlay. The first four are written out in tracker.css and overlay.js (the first is the app's
// own cream, orange and sky blue, and is the default); the rest are built here from a few colours each. This file also fills the colour pickers.
(function (root) {
  "use strict";

  // hero: the two colours behind the race banner. ink: its text. lead: your lane on the level track.
  const BUILT_IN = [
    { id: "day", name: "Classic", group: "Light", bg: "#f6e7c5", surface: "#fffaea", accent: "#f08a1d", hero: ["#69c3fb", "#bfe5ff"], ink: "#3b1d06", lead: "#f08a1d" },
    { id: "night", name: "Night", group: "Dark", bg: "#141824", surface: "#1d2334", accent: "#f29429", hero: ["#2c3555", "#1a2033"], ink: "#f3ede2", lead: "#f29429" },
    { id: "slime", name: "Slime", group: "Light", bg: "#e3f4e6", surface: "#f7fdf8", accent: "#2c9e4b", hero: ["#a8e670", "#e2f8cc"], ink: "#16300c", lead: "#2c9e4b" },
    { id: "pink_bean", name: "Pink Bean", group: "Light", bg: "#fae6ef", surface: "#fff8fb", accent: "#df5492", hero: ["#ffb6d9", "#ffe4f2"], ink: "#4a1c34", lead: "#df5492" },
  ];

  //           id            name           bg         surface    text       accent     exp        mesos      hero top   hero bottom
  const DARK = [
    ["race", "Race Night", "#0f091e", "#130c24", "#f7f4ff", "#c8ff00", "#c8ff00", "#ffcf4a", "#1b1233", "#130c24"],
    ["midnight", "Midnight", "#000000", "#0d0f12", "#eef2f6", "#38d6ff", "#38d6ff", "#ffd166", "#10202a", "#05080a"],
    ["ocean", "Deep Ocean", "#06151f", "#0c2331", "#e4f4fa", "#2fd3c0", "#5cc8ff", "#ffcb5c", "#0f3a4f", "#08202d"],
    ["forest", "Forest", "#0c1710", "#14241a", "#eaf3e4", "#9bd356", "#7fd4c1", "#f2c14e", "#22402a", "#122017"],
    ["ember", "Ember", "#170b08", "#26130e", "#fbeee6", "#ff6a2b", "#ffa23a", "#ffd25e", "#4a1c0e", "#200d08"],
    ["crimson", "Crimson", "#16070b", "#250d14", "#fcebee", "#ff4d6d", "#ff8fa3", "#ffc65c", "#4a0f20", "#1f080e"],
    ["grape", "Grape Soda", "#140d24", "#211638", "#f1ebff", "#b28dff", "#8fd3ff", "#ffd36e", "#3a2466", "#1a1030"],
    ["synthwave", "Synthwave", "#12082b", "#1d1040", "#f6eaff", "#ff4fd8", "#41e9ff", "#ffe45e", "#45137a", "#170a38"],
    ["terminal", "Terminal", "#030805", "#08140c", "#d5f7de", "#36e27a", "#36e27a", "#e7d75a", "#0d2b17", "#041009"],
    ["gold_rush", "Gold Rush", "#0e0b04", "#1a150a", "#faf2da", "#f6c445", "#8fd0ff", "#f6c445", "#3a2c08", "#151004"],
    ["slate", "Slate", "#15181c", "#1f2429", "#edf0f3", "#7aa7ff", "#7aa7ff", "#e9bd6a", "#2c343d", "#1a1e23"],
    ["coffee", "Coffee", "#171009", "#241a11", "#f5ead9", "#d99a52", "#86c5d8", "#ecc274", "#3d2a18", "#1d140c"],
  ];
  const LIGHT = [
    ["snow", "Snow", "#f2f4f7", "#ffffff", "#16202c", "#2563eb", "#2563eb", "#a86400", "#dbe7ff", "#f5f8ff"],
    ["arctic", "Arctic", "#e4f2f5", "#f8fdfe", "#0f2f38", "#0e8fa8", "#1769b0", "#9a6600", "#a9e4ee", "#e3f7fa"],
    ["sakura", "Sakura", "#fcefee", "#fffafa", "#43202a", "#d6486b", "#4a67c4", "#a5620a", "#ffcdd3", "#fff0f1"],
    ["lavender", "Lavender", "#f0ecfa", "#fcfbff", "#2a2150", "#7455d6", "#3d6fd1", "#9c6200", "#d5c9f7", "#f2eeff"],
    ["mint", "Mint Choc", "#e9f5ee", "#fbfffc", "#2d221b", "#7a4f35", "#117a63", "#94610a", "#b5e8cf", "#e8faf0"],
    ["sunset", "Sunset", "#ffeadc", "#fffaf5", "#40190f", "#e2552c", "#8e44ad", "#9d5b00", "#ffb995", "#ffe3b8"],
    ["lemon", "Lemonade", "#fbf6d4", "#fffef4", "#33300c", "#8a7a00", "#1f6fb2", "#a35a00", "#ffe95c", "#fff6b8"],
    ["paper", "Ink & Paper", "#eeece6", "#fbfaf7", "#141414", "#1f1f1f", "#1f4fa8", "#8a5a00", "#dcd8cc", "#f4f2ec"],
  ];

  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const hex = c => "#" + c.map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
  const mix = (a, b, t) => { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)); };
  const alpha = (h, a) => "rgba(" + rgb(h).join(",") + "," + a + ")";
  const lum = h => { const [r, g, b] = rgb(h).map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  /** the colour, pushed towards `towards` only as far as it takes to be readable on every background */
  function readable(colour, backgrounds, towards, need = 4.5) {
    for (let t = 0; t <= 1.001; t += 0.05) {
      const c = mix(colour, towards, Math.min(t, 1));
      if (backgrounds.every(b => contrast(c, b) >= need)) return c;
    }
    return towards;
  }
  const textOn = c => (contrast(c, "#ffffff") >= contrast(c, "#120c06") ? "#ffffff" : "#120c06");

  function build(row, dark) {
    const [id, name, bg, surface, text, accentIn, expIn, mesosIn, top, bottom] = row;
    const surface2 = mix(surface, text, 0.05), hover = mix(surface, text, 0.1), on = [surface, surface2, bg];
    const fix = c => readable(c, on, text);
    const accent = dark ? accentIn : readable(accentIn, [surface], text, 3.4);
    const exp = fix(expIn), mesos = fix(mesosIn), good = fix(dark ? "#5ee08a" : "#1b7f37"), bad = fix(dark ? "#ff7b72" : "#c2352b");
    const muted = fix(mix(text, surface, 0.3)), faint = readable(mix(text, surface, 0.45), [surface], text, 3.2);
    const ink = dark ? text : mix(text, "#000000", 0.1);
    return {
      id, name, group: dark ? "Dark" : "Light", bg, surface, accent, hero: [top, bottom], ink: readable(ink, [top, bottom], dark ? "#ffffff" : "#000000"), lead: accent,
      vars: {
        "--bg": bg, "--surface": surface, "--surface-2": surface2, "--surface-hover": hover, "--header-bg": surface,
        "--border": mix(surface, text, 0.16), "--border-strong": mix(surface, text, 0.32), "--text": text, "--text-muted": muted, "--text-faint": faint,
        "--accent": accent, "--accent-hover": mix(accent, dark ? "#ffffff" : "#000000", 0.14), "--accent-text": textOn(accent),
        "--gold": dark ? mesosIn : "#ffc93c", "--gold-soft": alpha(dark ? mesosIn : "#ffc93c", 0.22), "--exp": exp, "--exp-soft": alpha(exp, 0.15), "--mesos": mesos, "--mesos-soft": alpha(mesos, 0.15),
        "--good": good, "--good-soft": alpha(good, 0.15), "--bad": bad, "--bad-soft": alpha(bad, 0.14), "--series-3": fix(dark ? "#c78bff" : "#8240b5"),
        "--focus": exp, "--shadow-sm": "0 1px 2px rgba(0,0,0," + (dark ? 0.35 : 0.08) + ")", "--shadow-md": "0 7px 22px rgba(0,0,0," + (dark ? 0.45 : 0.13) + ")",
        "--mm-high": fix(dark ? "#ff9c38" : "#b95404"), "--mm-star": mesos,
        // in the dark schemes the time to level and the profit light up in the accent colour
        ...(dark ? { "--rs-big": accent, "--rs-net": accent } : {}),
        ...(id === "race" ? { "--header-bg": "#0b0716", "--border": "#2e2250", "--border-strong": "#4d3b82", "--surface-2": "#1b1233", "--text-muted": "#bdb1de",
          "--good": "#c8ff00", "--bad": "#ff5e7e", "--rs-track": "#221740", "--rs-pin": "#ffffff" } : {}),
      },
      overlay: {
        "outer": mix(accentIn, "#000000", dark ? 0.7 : 0.55), "edge-hi": mix(accentIn, "#ffffff", 0.3),
        "frame-top": dark ? mix(top, "#ffffff", 0.06) : mix(top, "#ffffff", 0.4), "frame-bot": dark ? mix(top, accentIn, 0.22) : mix(accentIn, "#ffffff", 0.45),
        "title-ink": dark ? text : mix(text, "#000000", 0.2), "parch": surface, "parch-edge": mix(surface, accentIn, 0.35), "parch-hi": surface2,
        "ink": text, "muted": muted, "head": readable(accentIn, [surface], text), "green": good, "red": bad, "blue": exp, "gold": mesosIn, "gold-dk": mesos,
        "strip": surface2, "strip-edge": mix(surface, accentIn, 0.35),
        // the map strip has white lettering, so its background stays dark enough for it
        "sky-top": dark ? bottom : mix(accentIn, "#000000", 0.2), "sky-bot": dark ? top : mix(accentIn, "#000000", 0.05), "shade": mix(accentIn, "#000000", dark ? 0.75 : 0.5),
        "warn": mix(surface, accentIn, 0.2), "btn-or-top": mix(accentIn, "#000000", 0.12), "btn-or-bot": mix(accentIn, "#000000", 0.38), "btn-or-bd": mix(accentIn, "#000000", 0.65),
        "btn-or-tx": "#fff", "row-alt": alpha(text, 0.05),
      },
    };
  }

  const list = BUILT_IN.concat(DARK.map(r => build(r, true)), LIGHT.map(r => build(r, false)));
  const rule = (selector, pairs) => selector + "{" + pairs.map(p => p[0] + ":" + p[1]).join(";") + "}";

  function pageCss() {
    return list.map(t => rule('[data-theme="' + t.id + '"]', Object.entries(t.vars || {}).concat([
      ["--hero-top", t.hero[0]], ["--hero-bottom", t.hero[1]], ["--hero-ink", t.ink], ["--lead", t.lead],
    ])) + rule(".swatch-" + t.id.replace("_", "-"), [["background", "linear-gradient(135deg," + t.surface + " 34%," + t.hero[0] + " 34% 66%," + t.accent + " 66%)"]])).join("\n");
  }
  const overlayCss = () => list.filter(t => t.overlay).map(t => rule(".mo-theme-" + t.id, Object.entries(t.overlay).map(([k, v]) => ["--mo-" + k, v]))).join("");

  function option(name, t) {
    const label = document.createElement("label");
    label.className = "theme-option";
    const input = document.createElement("input");
    input.type = "radio"; input.name = name; input.value = t.id;
    const swatch = document.createElement("span");
    swatch.className = "theme-swatch swatch-" + t.id.replace("_", "-");
    const text = document.createElement("span");
    text.textContent = t.name;
    label.append(input, swatch, text);
    return label;
  }

  function fillPickers() {
    const settings = document.getElementById("setting-theme"), quick = document.getElementById("quick-theme");
    for (const [box, name] of [[settings, "setting-theme"], [quick, "quick-theme"]]) {
      if (!box) continue;
      box.replaceChildren();
      for (const group of ["Light", "Dark"]) {
        const head = document.createElement("span");
        head.className = "theme-group"; head.textContent = group;
        box.append(head, ...list.filter(t => t.group === group).map(t => option(name, t)));
      }
    }
    if (!settings || !quick) return;
    // the quick menu on the Live tab goes through the Settings control, so there is one path for saving the choice
    quick.addEventListener("change", e => {
      const same = settings.querySelector('input[value="' + e.target.value + '"]');
      if (same) { same.checked = true; same.dispatchEvent(new Event("change", { bubbles: true })); }
    });
    const menu = quick.closest("details");
    const mark = () => quick.querySelectorAll("input").forEach(i => { i.checked = i.value === document.documentElement.dataset.theme; });
    menu.addEventListener("toggle", mark);
    document.addEventListener("click", e => { if (menu.open && !menu.contains(e.target)) menu.open = false; });
    document.addEventListener("keydown", e => { if (e.key === "Escape") menu.open = false; });
  }

  root.MesoThemes = { list, ids: list.map(t => t.id), pageCss, overlayCss };
  if (typeof document !== "undefined") {
    const style = document.createElement("style");
    style.textContent = pageCss();
    document.head.appendChild(style);
    fillPickers();
  }
})(typeof window !== "undefined" ? window : globalThis);
