(function () {
  "use strict";

  var STYLE_ID = "mm-styles";

  var CSS = [
    ":root, [data-theme='day'], [data-theme='slime'], [data-theme='pink_bean'] {",
    "  --mm-high: #c85f06;",
    "  --mm-star: #d69800;",
    "}",
    "[data-theme='night'] {",
    "  --mm-high: #ff9c38;",
    "  --mm-star: var(--gold);",
    "}",
    ".mm-head { flex-wrap: wrap; row-gap: 6px; }",
    ".mm-head-main { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; min-width: 0; }",
    ".mm-map-info { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px; min-width: 0; }",
    ".mm-map-name { font-family: 'Fredoka', sans-serif; font-weight: 500; font-size: 14px; color: var(--text); }",
    ".mm-map-region { font-size: 12.5px; color: var(--text-muted); }",
    ".mm-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin-bottom: 10px; }",
    ".mm-search { flex: 1 1 190px; min-width: 0; height: 32px; padding: 4px 10px; font-size: 13.5px; }",
    ".mm-check-label { display: inline-flex; align-items: center; gap: 7px; font-family: 'Fredoka', sans-serif; font-size: 13px; color: var(--text-muted); cursor: pointer; user-select: none; white-space: nowrap; }",
    ".mm-check-label input { width: 15px; height: 15px; accent-color: var(--accent); cursor: pointer; }",
    ".mm-empty { padding: 16px 12px; border: 1px dashed var(--border); border-radius: 9px; color: var(--text-muted); font-size: 13.5px; }",
    ".mm-scroll { max-height: 520px; overflow-y: auto; border: 1px solid var(--border); border-radius: 9px; background: var(--surface); }",
    ".mm-table { width: 100%; border-collapse: separate; border-spacing: 0; }",
    ".mm-table thead th { position: sticky; top: 0; z-index: 3; background: var(--surface-2); border-bottom: 1.5px solid var(--border); }",
    ".mm-col-rate, .mm-col-val { width: 1%; }",
    ".mm-mob-row td { padding: 0; background: var(--surface-2); border-bottom: 1px solid var(--border); }",
    ".mm-mob-btn { width: 100%; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; padding: 8px 10px; border: 0; background: transparent; text-align: left; cursor: pointer; transition: background-color 0.12s ease; }",
    ".mm-mob-btn:hover { background: var(--surface-hover); }",
    ".mm-chev { width: 0; height: 0; border-top: 4.5px solid transparent; border-bottom: 4.5px solid transparent; border-left: 6px solid var(--text-muted); flex-shrink: 0; transition: transform 0.14s ease; }",
    ".mm-mob-btn[aria-expanded='true'] .mm-chev { transform: rotate(90deg); }",
    ".mm-mob-name { font-family: 'Fredoka', sans-serif; font-weight: 600; font-size: 14px; color: var(--text); }",
    ".mm-mob-meta { margin-left: auto; display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }",
    ".mm-mob-stat { font-size: 12px; color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }",
    ".mm-mob.is-collapsed .mm-drop { display: none; }",
    ".mm-drop td { padding: 6px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }",
    ".mm-drop:hover td { background: var(--surface-hover); }",
    ".mm-table tbody:last-of-type tr:last-child td { border-bottom: 0; }",
    ".mm-item-cell { white-space: normal; overflow-wrap: break-word; word-break: break-word; line-height: 1.35; }",
    ".mm-tick { color: var(--good); font-weight: 700; margin-right: 4px; }",
    ".mm-star { color: var(--mm-star); margin-right: 4px; }",
    ".mm-item-name { color: var(--text); }",
    ".mm-item-name.is-high { color: var(--mm-high); font-weight: 600; }",
    ".mm-item-name.is-picked { color: var(--good); font-weight: 600; }",
    ".mm-rate-high { color: var(--exp); font-weight: 600; }",
    ".mm-rate-mid { color: var(--text); }",
    ".mm-rate-low { color: var(--text-faint); }",
    ".mm-measured { display: inline-block; margin-left: 4px; padding: 0 4px; border-radius: 999px; border: 1px solid var(--border-strong); background: var(--surface-2); color: var(--text-muted); font-size: 10px; line-height: 1.35; vertical-align: 1px; cursor: help; }",
    ".mm-val { color: var(--mesos); }",
    ".mm-val.is-null { color: var(--text-faint); }",
    ".mm-drop-empty td { text-align: center; color: var(--text-faint); font-size: 12.5px; padding: 10px; }",
    ".mm-foot { margin-top: 8px; font-size: 12.5px; color: var(--text-faint); }"
  ].join("\n");

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    var style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = CSS;
    document.head.appendChild(style);
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function formatNum(n) {
    return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  function buildKey(view) {
    if (!view || !view.capturing) return "idle";
    var map = view.map || {};
    var mapName = map.name || "";
    var loc = map.location || "";
    if (!mapName) return map.located === false ? "no-minimap" : "reading";
    var mon = view.monsters;
    if (!mon) return "loading|" + mapName + "|" + loc;
    if (!mon.known) return "unknown|" + mapName + "|" + loc + "|" + (mon.map || "");
    var mobs = mon.mobs || [];
    var head = (mon.map || mapName) + "|" + loc + "|" + (mon.levels || "");
    if (!mobs.length) return "empty|" + head;
    var parts = ["ready", head];
    for (var i = 0; i < mobs.length; i++) {
      var m = mobs[i];
      parts.push("\x1e" + m.name + "|" + (m.level == null ? "" : m.level) + "|" + (m.count == null ? "" : m.count));
      var drops = m.drops || [];
      for (var j = 0; j < drops.length; j++) {
        var d = drops[j];
        parts.push(
          "\x1f" + d.item + "|" +
          (d.rate == null ? "" : d.rate) + "|" +
          (d.measured == null ? "" : d.measured) + "|" +
          (d.value == null ? "" : d.value) + "|" +
          (d.high ? 1 : 0) + (d.picked ? 1 : 0)
        );
      }
    }
    return parts.join("");
  }

  function mount(container) {
    injectStyles();
    container.textContent = "";

    var head = el("div", "panel-head mm-head");
    var headMain = el("div", "mm-head-main");
    var title = el("h2", null, "Monsters here");
    var mapInfo = el("div", "mm-map-info");
    var mapNameEl = el("span", "mm-map-name");
    var mapRegionEl = el("span", "mm-map-region");
    var mapLevelsEl = el("span", "pill");
    mapInfo.hidden = true;
    mapInfo.appendChild(mapNameEl);
    mapInfo.appendChild(mapRegionEl);
    mapInfo.appendChild(mapLevelsEl);
    headMain.appendChild(title);
    headMain.appendChild(mapInfo);
    head.appendChild(headMain);

    var toolbar = el("div", "mm-toolbar");
    toolbar.hidden = true;
    var searchInput = el("input", "mm-search");
    searchInput.type = "search";
    searchInput.placeholder = "Filter drops by item...";
    searchInput.setAttribute("aria-label", "Filter drops by item");

    var checkLabel = el("label", "mm-check-label");
    var valuableCheck = document.createElement("input");
    valuableCheck.type = "checkbox";
    checkLabel.appendChild(valuableCheck);
    checkLabel.appendChild(el("span", null, "Valuable only"));
    toolbar.appendChild(searchInput);
    toolbar.appendChild(checkLabel);

    var emptyEl = el("p", "mm-empty");

    var scrollEl = el("div", "mm-scroll");
    scrollEl.hidden = true;
    var table = el("table", "data-table mm-table");
    var thead = document.createElement("thead");
    var headRow = document.createElement("tr");
    headRow.appendChild(el("th", "mm-col-item", "Item"));
    headRow.appendChild(el("th", "num mm-col-rate", "Chance"));
    headRow.appendChild(el("th", "num mm-col-val", "Value"));
    thead.appendChild(headRow);
    table.appendChild(thead);

    var noMatchBody = el("tbody", "mm-no-match");
    noMatchBody.hidden = true;
    var noMatchRow = el("tr", "empty-row");
    var noMatchCell = el("td", null, "No drops match your filter.");
    noMatchCell.colSpan = 3;
    noMatchRow.appendChild(noMatchCell);
    noMatchBody.appendChild(noMatchRow);
    table.appendChild(noMatchBody);
    scrollEl.appendChild(table);

    var footEl = el("p", "mm-foot", "Drop chances are approximate, from community reference data.");
    footEl.hidden = true;

    container.appendChild(head);
    container.appendChild(toolbar);
    container.appendChild(emptyEl);
    container.appendChild(scrollEl);
    container.appendChild(footEl);

    var lastKey = null;
    var lastMapId = "";
    var openState = Object.create(null);
    var valToggled = Object.create(null);
    var mobEntries = [];

    function applyFilter() {
      var needle = searchInput.value.trim().toLowerCase();
      var searching = needle.length > 0;
      var valOnly = valuableCheck.checked;
      var filtering = searching || valOnly;
      var anyVisible = false;

      for (var i = 0; i < mobEntries.length; i++) {
        var entry = mobEntries[i];
        var shown = 0;
        for (var j = 0; j < entry.rows.length; j++) {
          var r = entry.rows[j];
          var match = (!valOnly || r.high) && (!searching || r.itemLower.indexOf(needle) !== -1);
          r.tr.hidden = !match;
          if (match) shown++;
        }

        if (filtering && shown === 0) {
          entry.tbody.hidden = true;
          continue;
        }

        entry.tbody.hidden = false;
        anyVisible = true;

        var total = entry.totalDrops;
        var unit = total === 1 ? " drop" : " drops";
        entry.dropsSpan.textContent = filtering ? (shown + " / " + total + unit) : (total + unit);

        var isOpen;
        if (searching) {
          isOpen = true;
        } else if (valOnly) {
          isOpen = entry.key in valToggled ? valToggled[entry.key] : true;
        } else {
          isOpen = !!openState[entry.key];
        }
        entry.tbody.classList.toggle("is-collapsed", !isOpen);
        entry.btn.setAttribute("aria-expanded", isOpen ? "true" : "false");
      }

      noMatchBody.hidden = anyVisible || mobEntries.length === 0;
    }

    searchInput.addEventListener("input", applyFilter);
    valuableCheck.addEventListener("change", function () {
      valToggled = Object.create(null);
      applyFilter();
    });

    function clearMobs() {
      for (var i = 0; i < mobEntries.length; i++) {
        table.removeChild(mobEntries[i].tbody);
      }
      mobEntries = [];
    }

    function showEmpty(message) {
      clearMobs();
      lastMapId = "";
      toolbar.hidden = true;
      scrollEl.hidden = true;
      footEl.hidden = true;
      emptyEl.textContent = message;
      emptyEl.hidden = false;
    }

    function renderMobs(mobs, mapId) {
      var isNewMap = mapId !== lastMapId;
      var savedScroll = isNewMap ? 0 : scrollEl.scrollTop;

      if (isNewMap) {
        openState = Object.create(null);
        valToggled = Object.create(null);
        for (var k = 0; k < mobs.length; k++) {
          openState[k + ":" + mobs[k].name] = mobs.length <= 3 || k === 0;
        }
        lastMapId = mapId;
      }

      clearMobs();
      var frag = document.createDocumentFragment();

      for (var i = 0; i < mobs.length; i++) {
        (function (mob, idx) {
          var key = idx + ":" + mob.name;
          if (!(key in openState)) openState[key] = mobs.length <= 3 || idx === 0;

          var tbody = el("tbody", "mm-mob");
          var mobRow = el("tr", "mm-mob-row");
          var mobCell = document.createElement("td");
          mobCell.colSpan = 3;

          var btn = el("button", "mm-mob-btn");
          btn.type = "button";
          var chev = el("span", "mm-chev");
          chev.setAttribute("aria-hidden", "true");
          btn.appendChild(chev);
          btn.appendChild(el("span", "mm-mob-name", String(mob.name || "")));

          var meta = el("span", "mm-mob-meta");
          if (mob.level != null) {
            meta.appendChild(el("span", "pill", "Lv. " + mob.level));
          }
          if (mob.count != null) {
            meta.appendChild(el("span", "mm-mob-stat", mob.count + (mob.count === 1 ? " spawn" : " spawns")));
          }
          var drops = mob.drops || [];
          var dropsSpan = el("span", "mm-mob-stat", drops.length + (drops.length === 1 ? " drop" : " drops"));
          meta.appendChild(dropsSpan);
          btn.appendChild(meta);

          btn.addEventListener("click", function () {
            if (searchInput.value.trim().length > 0) return;
            var next;
            if (valuableCheck.checked) {
              next = !(key in valToggled ? valToggled[key] : true);
              valToggled[key] = next;
            } else {
              next = !openState[key];
              openState[key] = next;
            }
            tbody.classList.toggle("is-collapsed", !next);
            btn.setAttribute("aria-expanded", next ? "true" : "false");
          });

          mobCell.appendChild(btn);
          mobRow.appendChild(mobCell);
          tbody.appendChild(mobRow);

          var rows = [];
          if (!drops.length) {
            var emptyDropRow = el("tr", "mm-drop mm-drop-empty");
            var emptyDropCell = el("td", null, "No drops listed.");
            emptyDropCell.colSpan = 3;
            emptyDropRow.appendChild(emptyDropCell);
            tbody.appendChild(emptyDropRow);
          } else {
            for (var j = 0; j < drops.length; j++) {
              var d = drops[j];
              var tr = el("tr", "mm-drop");

              var itemCell = el("td", "mm-item-cell");
              if (d.picked) {
                var tick = el("span", "mm-tick", "✓");
                tick.title = "Picked up this session";
                itemCell.appendChild(tick);
              }
              if (d.high) {
                var star = el("span", "mm-star", "★");
                star.title = "Valuable drop";
                itemCell.appendChild(star);
              }
              var nameCls = "mm-item-name" + (d.high ? " is-high" : "") + (d.picked ? " is-picked" : "");
              var itemName = String(d.item || "");
              itemCell.appendChild(el("span", nameCls, itemName));
              tr.appendChild(itemCell);

              var rateCell = el("td", "num");
              var hasRate = typeof d.rate === "number" && isFinite(d.rate);
              var rateCls = !hasRate || d.rate < 5 ? "mm-rate-low" : (d.rate >= 25 ? "mm-rate-high" : "mm-rate-mid");
              rateCell.appendChild(el("span", rateCls, hasRate ? (String(d.rate) + "%") : "?"));
              if (typeof d.measured === "number" && isFinite(d.measured)) {
                var badge = el("span", "mm-measured", "m");
                badge.title = "Measured by players over " + formatNum(d.measured) + (d.measured === 1 ? " kill" : " kills");
                rateCell.appendChild(badge);
              }
              tr.appendChild(rateCell);

              var hasVal = typeof d.value === "number" && isFinite(d.value);
              var valCell = el("td", "num mm-val" + (hasVal ? "" : " is-null"), hasVal ? formatNum(d.value) : "–");
              tr.appendChild(valCell);

              tbody.appendChild(tr);
              rows.push({ tr: tr, itemLower: itemName.toLowerCase(), high: !!d.high });
            }
          }

          frag.appendChild(tbody);
          mobEntries.push({ key: key, tbody: tbody, btn: btn, dropsSpan: dropsSpan, totalDrops: drops.length, rows: rows });
        })(mobs[i], i);
      }

      table.insertBefore(frag, noMatchBody);
      emptyEl.hidden = true;
      toolbar.hidden = false;
      scrollEl.hidden = false;
      footEl.hidden = false;
      applyFilter();
      scrollEl.scrollTop = savedScroll;
    }

    function updateHeader(view) {
      if (!view || !view.capturing) {
        mapInfo.hidden = true;
        return;
      }
      var map = view.map || {};
      var mon = view.monsters;
      var name = (mon && mon.map) || map.name || "";
      if (!name) {
        mapInfo.hidden = true;
        return;
      }
      mapNameEl.textContent = name;
      var loc = map.location || "";
      if (loc && loc !== name) {
        mapRegionEl.textContent = "· " + loc;
        mapRegionEl.hidden = false;
      } else {
        mapRegionEl.hidden = true;
      }
      var levels = mon && mon.levels ? mon.levels : "";
      if (levels) {
        mapLevelsEl.textContent = levels;
        mapLevelsEl.hidden = false;
      } else {
        mapLevelsEl.hidden = true;
      }
      mapInfo.hidden = false;
    }

    function update(view) {
      var key = buildKey(view);
      if (key === lastKey) return;
      lastKey = key;

      updateHeader(view);

      if (!view || !view.capturing) {
        showEmpty("Start tracking to see what drops on your map.");
        return;
      }
      var map = view.map || {};
      if (!map.name) {
        showEmpty(
          map.located === false
            ? "Minimap not visible. Open the minimap in the game so the map name can be read."
            : "Reading the map name..."
        );
        return;
      }
      var mon = view.monsters;
      if (!mon) {
        showEmpty("Looking up this map...");
        return;
      }
      if (!mon.known) {
        showEmpty("This map isn't in the monster database yet.");
        return;
      }
      var mobs = mon.mobs || [];
      if (!mobs.length) {
        showEmpty("No monsters here (town or safe map).");
        return;
      }

      var mobNames = [];
      for (var i = 0; i < mobs.length; i++) mobNames.push(mobs[i].name);
      var mapId = (mon.map || map.name) + "|" + mobNames.join("\x1f");
      renderMobs(mobs, mapId);
    }

    update(null);
    return { update: update };
  }

  window.MesoMonsters = { mount: mount };
})();