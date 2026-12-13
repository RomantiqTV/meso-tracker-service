// The search box above the settings: shows only the settings whose name, description or choices contain every word typed.
(function () {
  "use strict";
  const panel = document.getElementById("panel-settings"), box = document.getElementById("settings-search");
  if (!panel || !box) return;
  const none = document.getElementById("settings-search-none");
  const text = (el) => (el ? el.textContent : "").toLowerCase();
  const show = (el, on) => el.classList.toggle("search-hidden", !on);

  function apply() {
    const words = box.value.toLowerCase().split(/\s+/).filter(Boolean);
    const has = (s) => words.every((w) => s.includes(w));
    let found = 0;
    for (const section of panel.querySelectorAll(".settings-group, .preview-panel")) {
      const title = text(section.querySelector("h2"));
      const whole = !words.length || has(title);          // the heading matched: keep the whole section
      let kept = 0;
      for (const item of section.querySelectorAll(".setting-row, .reorder-row, .disabled-item")) {
        const on = whole || has(title + " " + text(item));
        show(item, on);
        if (on) kept++;
      }
      for (const group of section.querySelectorAll(".disabled-group")) show(group, whole || Boolean(group.querySelector(".disabled-item:not(.search-hidden)")));
      for (const note of section.querySelectorAll(".topbar-desc, .preview-note, #overlay-preview-mount")) show(note, whole || (kept > 0 && note.matches(".topbar-desc")));
      show(section, whole || kept > 0);
      if (whole || kept > 0) found++;
      const link = section.id && panel.querySelector('.settings-nav-link[href="#' + section.id + '"]');
      if (link) show(link, whole || kept > 0);
    }
    none.hidden = found > 0;
  }

  box.addEventListener("input", apply);
  box.addEventListener("keydown", (e) => { if (e.key === "Escape") { box.value = ""; apply(); } });
  // the top bar list is redrawn when it changes
  const list = document.getElementById("setting-topbar-items");
  if (list) new MutationObserver(apply).observe(list, { childList: true, subtree: true });
})();
