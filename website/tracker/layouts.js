// The pop-up where the player picks a layout and colour theme (written by Gemini).
(function (root) {
  "use strict";

  const VALID = { casual: true, gamer: true, competitive: true };
  let themesFilled = false;
  let wired = false;
  let activeHandlers = null;
  let finished = true;

  function buildThemeOption(t) {
    const label = document.createElement("label");
    label.className = "theme-option";
    const input = document.createElement("input");
    input.type = "radio";
    input.name = "pick-theme";
    input.value = t.id;
    const swatch = document.createElement("span");
    swatch.className = "theme-swatch swatch-" + t.id.replace("_", "-");
    const text = document.createElement("span");
    text.textContent = t.name;
    label.append(input, swatch, text);
    return label;
  }

  function fillThemes() {
    if (themesFilled) return;
    const box = document.getElementById("pick-theme");
    const list = root.MesoThemes && root.MesoThemes.list;
    if (!box || !Array.isArray(list) || !list.length) return;
    box.replaceChildren();
    for (const group of ["Light", "Dark"]) {
      const head = document.createElement("span");
      head.className = "theme-group";
      head.textContent = group;
      box.append(head, ...list.filter(t => t.group === group).map(buildThemeOption));
    }
    themesFilled = true;
  }

  function selectedLayout(dlg) {
    const checked = dlg.querySelector('input[name="pick-layout"]:checked');
    return checked && VALID[checked.value] ? checked.value : "competitive";
  }

  function finish(dlg) {
    if (finished) return;
    finished = true;
    const layout = selectedLayout(dlg);
    const done = activeHandlers && activeHandlers.done;
    activeHandlers = null;
    if (dlg.open) dlg.close();
    if (typeof done === "function") done(layout);
  }

  function wire(dlg) {
    if (wired) return;
    wired = true;

    const themeBox = document.getElementById("pick-theme");
    if (themeBox) {
      themeBox.addEventListener("change", e => {
        if (e.target && e.target.name === "pick-theme" && activeHandlers && typeof activeHandlers.theme === "function") {
          activeHandlers.theme(e.target.value);
        }
      });
    }

    const go = document.getElementById("layout-picker-go");
    if (go) {
      go.addEventListener("click", () => finish(dlg));
    }

    dlg.addEventListener("cancel", e => {
      e.preventDefault();
      finish(dlg);
    });

    dlg.addEventListener("close", () => finish(dlg));
  }

  function open(current, theme, handlers) {
    const dlg = document.getElementById("layout-picker");
    if (!dlg || dlg.open) return;

    fillThemes();
    wire(dlg);

    const layout = VALID[current] ? current : "competitive";
    dlg.querySelectorAll('input[name="pick-layout"]').forEach(input => {
      input.checked = input.value === layout;
    });

    const activeTheme = theme || document.documentElement.dataset.theme || "day";
    dlg.querySelectorAll('input[name="pick-theme"]').forEach(input => {
      input.checked = input.value === activeTheme;
    });

    const body = dlg.querySelector(".layout-picker-body");
    if (body) body.scrollTop = 0;

    activeHandlers = handlers || null;
    finished = false;
    dlg.showModal();
  }

  root.MesoLayoutPicker = { open };
})(typeof window !== "undefined" ? window : globalThis);
