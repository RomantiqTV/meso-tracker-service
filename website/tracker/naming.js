// Pickups nothing could name: a picture of the line, and a box to say what it was. The answer is remembered.
(function () {
  "use strict";
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function mount(box, on) {
    const head = el("div", "panel-head");
    head.appendChild(el("h2", null, "Name these items"));
    box.appendChild(head);
    box.appendChild(el("p", "muted-note unnamed-note", "The tracker could not read these names. Type what each one was and it will know it next time."));
    const list = el("div", "unnamed-list");
    box.appendChild(list);
    const choices = el("datalist");
    choices.id = "meso-item-names";
    box.appendChild(choices);
    const rows = new Map();          // id -> element; rows are never rebuilt, so what is being typed stays

    // the line as it was on screen, twice the size, from where its text starts
    function picture(u) {
      const lit = x => { for (let y = 0; y < u.height; y++) { const i = (y * u.width + x) * 3; if (Math.max(u.rgb[i], u.rgb[i + 1], u.rgb[i + 2]) > 200) return true; } return false; };
      let left = 0;
      while (left < u.width - 60 && !lit(left)) left++;
      left = Math.max(0, left - 6);
      const full = el("canvas");
      full.width = u.width; full.height = u.height;
      const data = full.getContext("2d").createImageData(u.width, u.height);
      for (let p = 0; p < u.width * u.height; p++) {
        data.data[p * 4] = u.rgb[p * 3]; data.data[p * 4 + 1] = u.rgb[p * 3 + 1]; data.data[p * 4 + 2] = u.rgb[p * 3 + 2]; data.data[p * 4 + 3] = 255;
      }
      full.getContext("2d").putImageData(data, 0, 0);
      const out = el("canvas", "unnamed-picture"), w = u.width - left;
      out.width = w * 2; out.height = u.height * 2;
      const g = out.getContext("2d");
      g.imageSmoothingEnabled = false;
      g.drawImage(full, left, 0, w, u.height, 0, 0, w * 2, u.height * 2);
      out.setAttribute("role", "img");
      out.setAttribute("aria-label", "The pickup line" + (u.raw ? ", read as " + u.raw : ""));
      return out;
    }

    function row(u) {
      const form = el("form", "unnamed-row");
      form.appendChild(picture(u));
      const controls = el("div", "unnamed-controls");
      const input = el("input");
      input.type = "text";
      input.maxLength = 80;
      input.placeholder = "Item name";
      input.setAttribute("list", choices.id);
      input.setAttribute("aria-label", "Name of the " + (u.tab || "") + " item picked up");
      const save = el("button", "btn btn-primary", "Save");
      save.type = "submit";
      const skip = el("button", "btn btn-ghost", "Skip");
      skip.type = "button";
      controls.append(el("span", "muted-note", "×" + u.qty + " " + (u.tab || "")), input, save, skip);
      form.appendChild(controls);
      form.addEventListener("submit", e => { e.preventDefault(); if (input.value.trim()) on.name(u.id, input.value.trim()); });
      skip.addEventListener("click", () => on.skip(u.id));
      return form;
    }

    return {
      setNames(names) {
        const all = document.createDocumentFragment();
        for (const n of names) { const o = el("option"); o.value = n; all.appendChild(o); }
        choices.replaceChildren(all);
      },
      update(view) {
        const waiting = view.unnamed || [], ids = new Set(waiting.map(u => u.id));
        for (const [id, node] of rows) if (!ids.has(id)) { node.remove(); rows.delete(id); }
        for (const u of waiting) if (!rows.has(u.id)) { const node = row(u); rows.set(u.id, node); list.appendChild(node); }
        box.hidden = waiting.length === 0;
      },
    };
  }

  window.MesoNaming = { mount };
})();
