(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const DASH = "\u2013";

  const TOP_BAR_CATALOG = [
    { key: "brand", label: "Title" },
    { key: "status", label: "Status, clock and spot" },
    { key: "exp_block", label: "EXP block (big EXP/hr)" },
    { key: "loot_block", label: "Loot block (mesos/hr, items)" },
    { key: "potion_hr", label: "Potion cost / hr" },
    { key: "net_hr", label: "Net / hr" },
    { key: "gross_hr", label: "Gross / hr" },
    { key: "exp_hr", label: "EXP / hr" },
    { key: "mesos_hr", label: "Mesos / hr" },
    { key: "items_hr", label: "Items / hr" },
    { key: "kills_hr", label: "Kills / hr" },
    { key: "exp_gained", label: "EXP gained" },
    { key: "kills", label: "Kills" },
    { key: "mesos_total", label: "Mesos picked up" },
    { key: "items_total", label: "Items picked up" },
    { key: "level_pct_hr", label: "Level % / hr" },
    { key: "time_to_level", label: "Time to level" },
    { key: "timer", label: "Session clock only" },
    { key: "map", label: "Spot name only" },
    { key: "btn_pause", label: "Pause button" },
    { key: "btn_reset", label: "Reset button" },
    { key: "btn_settings", label: "Settings button" }
  ];

  const DEFAULT_SETTINGS = {
    theme: "day",
    overlayStyle: "panel",
    overlayCollapsed: false,
    barFields: ["net_per_hour"],
    mainFields: [
      "exp_gained", "kills", "exp_per_hour", "level_pct_per_hour", "time_to_level",
      "mesos_picked_up", "mesos_per_hour", "items_picked_up", "item_value_npc",
      "item_list", "supplies_detail", "potion_cost_per_hour", "gross_per_hour", "net_per_hour"
    ],
    topBarItems: [
      "brand", "status", "exp_block", "time_to_level", "loot_block",
      "net_hr", "btn_pause", "btn_reset", "btn_settings"
    ],
    listRows: 6,
    itemSort: "recent",
    autoPauseS: 60,
    levelUpCelebration: false,
    csvItems: false,
    csvTimeline: false
  };

  const DEFAULT_VIEW = {
    status: { phase: "loading", message: "Loading..." },
    capturing: false,
    running: true,
    autoPaused: false,
    runLabel: "",
    durationS: 0,
    game: { size: null, msPerFrame: null, expBar: null, expPct: null, lines: 0 },
    exp: {
      total: null, perHour: null, pctGained: null, pctPerHour: null,
      timeToLevelH: null, kills: null, killsPerHour: null
    },
    mesos: { total: null, perHour: null },
    items: { pickedUp: null, perHour: null, valueTotal: null, valuePerHour: null, list: [] },
    potions: null,
    theoretical: { grossPerHour: null, netPerHour: null },
    samples: []
  };

  const SERIES_FILLS = ["var(--exp)", "var(--accent)", "var(--good)", "var(--series-3)"];
  const COMPARE_MARKERS = ["circle", "square", "diamond", "triangle"];

  let actions = {};
  let els = {};
  let initialized = false;
  let currentSettings = Object.assign({}, DEFAULT_SETTINGS);
  let currentView = null;
  let allRuns = [];
  let activeTab = "live";
  let selectedRunId = null;
  let comparedIds = [];
  let runSort = { key: "startedAt", dir: "desc" };
  let runFilter = "";
  let previewOverlay = null;

  let lastSamplesKey = null;
  let lastSuppliesKey = null;
  let lastItemsKey = null;
  let prevExpPct = null;
  let celebrationTimer = null;
  let resizeTimer = null;

  let resetBtnConfirm = null;
  let clearRunsConfirm = null;
  let deleteRunConfirm = null;

  function $(id) {
    return document.getElementById(id);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const k in attrs) {
        if (Object.prototype.hasOwnProperty.call(attrs, k) && attrs[k] !== undefined) {
          node.setAttribute(k, String(attrs[k]));
        }
      }
    }
    return node;
  }

  function setText(node, value) {
    const str = String(value);
    if (node && node.textContent !== str) {
      node.textContent = str;
    }
  }

  function isNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function fmtInt(v) {
    if (!isNum(v)) return DASH;
    return Math.round(v).toLocaleString("en-AU");
  }

  function fmtRate(v) {
    if (!isNum(v)) return DASH;
    if (Math.round(Math.abs(v)) >= 10000000) {
      return (v / 1000000).toFixed(2) + "M";
    }
    return Math.round(v).toLocaleString("en-AU");
  }

  function fmtClock(seconds) {
    if (!isNum(seconds)) return DASH;
    const sec = Math.max(0, Math.floor(seconds));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    return (
      String(h).padStart(2, "0") + ":" +
      String(m).padStart(2, "0") + ":" +
      String(s).padStart(2, "0")
    );
  }

  function fmtTtl(hours) {
    if (!isNum(hours) || hours < 0) return DASH;
    if (hours >= 99) return "99h+";
    const totalMin = Math.round(hours * 60);
    if (totalMin >= 99 * 60) return "99h+";
    const h = Math.floor(totalMin / 60);
    const m = totalMin % 60;
    return h + "h " + String(m).padStart(2, "0") + "m";
  }

  function fmtPct(v) {
    if (!isNum(v)) return DASH;
    return v.toFixed(2) + "%";
  }

  function fmtPctHr(v) {
    if (!isNum(v)) return DASH;
    return v.toFixed(2) + "%/hr";
  }

  function fmtAxisVal(v) {
    if (!isNum(v) || v === 0) return "0";
    const abs = Math.abs(v);
    if (abs >= 1000000) {
      return (v / 1000000).toFixed(abs >= 10000000 ? 1 : 2).replace(/\.?0+$/, "") + "M";
    }
    if (abs >= 1000) {
      return (v / 1000).toFixed(abs >= 100000 ? 0 : 1).replace(/\.0$/, "") + "k";
    }
    return String(Math.round(v));
  }

  function fmtAxisTime(sec, maxSec) {
    const s = Math.max(0, Math.round(sec));
    if (maxSec < 120) return s + "s";
    if (maxSec < 3600) return Math.floor(s / 60) + "m";
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    return h + "h" + String(m).padStart(2, "0") + "m";
  }

  function fmtShortDate(iso) {
    if (!iso) return DASH;
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return DASH;
    return d.toLocaleDateString("en-AU", { day: "numeric", month: "short" }) +
      ", " + d.toLocaleTimeString("en-AU", { hour: "2-digit", minute: "2-digit", hour12: false });
  }

  function fmtBarDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleDateString("en-AU", { day: "numeric", month: "short" });
  }

  function fmtFullDate(iso) {
    if (!iso) return "Run details";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "Run details";
    return d.toLocaleDateString("en-AU", {
      day: "numeric", month: "short", year: "numeric"
    }) + " at " + d.toLocaleTimeString("en-AU", {
      hour: "2-digit", minute: "2-digit", hour12: false
    });
  }

  function niceMax(rawMax) {
    if (!isNum(rawMax) || rawMax <= 0) return 100;
    const exp = Math.pow(10, Math.floor(Math.log10(rawMax)));
    const frac = rawMax / exp;
    let nice;
    if (frac <= 1.2) nice = 1.2;
    else if (frac <= 1.5) nice = 1.5;
    else if (frac <= 2) nice = 2;
    else if (frac <= 2.5) nice = 2.5;
    else if (frac <= 3) nice = 3;
    else if (frac <= 4) nice = 4;
    else if (frac <= 5) nice = 5;
    else if (frac <= 6) nice = 6;
    else if (frac <= 8) nice = 8;
    else nice = 10;
    return nice * exp;
  }

  function wireTwoStep(btn, onConfirm) {
    const origText = btn.textContent;
    let armed = false;
    let timer = null;

    function reset() {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      if (armed) {
        armed = false;
        btn.textContent = origText;
        btn.classList.remove("is-confirm");
      }
    }

    btn.addEventListener("click", function () {
      if (btn.disabled) return;
      if (!armed) {
        armed = true;
        btn.textContent = "Sure?";
        btn.classList.add("is-confirm");
        timer = setTimeout(reset, 3000);
      } else {
        reset();
        onConfirm();
      }
    });

    return reset;
  }

  function isReducedMotion() {
    return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  function cacheElements() {
    els = {
      loginScreen: $("login-screen"),
      loginForm: $("login-form"),
      loginEmail: $("login-email"),
      loginKey: $("login-key"),
      loginMessage: $("login-message"),
      loginSubmit: $("login-submit"),

      appShell: $("app-shell"),
      tabButtons: [
        $("tab-btn-live"),
        $("tab-btn-runs"),
        $("tab-btn-settings")
      ],
      tabPanels: {
        live: $("panel-live"),
        runs: $("panel-runs"),
        settings: $("panel-settings")
      },
      navRunsCount: $("nav-runs-count"),
      headerStatusDot: $("header-status-dot"),
      headerStatusText: $("header-status-text"),
      headerEmail: $("header-email"),
      btnHeaderSignout: $("btn-header-signout"),

      btnStart: $("btn-start"),
      btnStop: $("btn-stop"),
      btnToggle: $("btn-toggle"),
      btnReset: $("btn-reset"),
      btnSaveRun: $("btn-save-run"),
      liveMapName: $("live-map-name"),
      btnPopout: $("btn-popout"),
      btnReport: $("btn-report"),
      liveGuide: $("live-guide"),
      liveNotice: $("live-notice"),

      kpiExpHr: $("kpi-exp-hr"),
      kpiExpSub: $("kpi-exp-sub"),
      kpiMesosHr: $("kpi-mesos-hr"),
      kpiMesosSub: $("kpi-mesos-sub"),
      kpiClock: $("kpi-clock"),
      kpiKillsSub: $("kpi-kills-sub"),
      kpiTtl: $("kpi-ttl"),
      kpiLevelBar: $("kpi-level-bar"),
      kpiLevelFill: $("kpi-level-fill"),
      kpiLevelSub: $("kpi-level-sub"),

      chartLiveExpMeta: $("chart-live-exp-meta"),
      chartLiveExp: $("chart-live-exp"),
      chartLiveMesosMeta: $("chart-live-mesos-meta"),
      chartLiveMesos: $("chart-live-mesos"),

      liveExpTotal: $("live-exp-total"),
      liveExpHr: $("live-exp-hr"),
      livePctGained: $("live-pct-gained"),
      livePctHr: $("live-pct-hr"),
      liveTtl: $("live-ttl"),
      liveExpBar: $("live-exp-bar"),
      liveKills: $("live-kills"),
      liveKillsHr: $("live-kills-hr"),

      livePricingNote: $("live-pricing-note"),
      liveSuppliesList: $("live-supplies-list"),
      livePotionCostHr: $("live-potion-cost-hr"),
      liveGrossHr: $("live-gross-hr"),
      liveNetHr: $("live-net-hr"),

      liveItemSort: $("live-item-sort"),
      liveMesosTotal: $("live-mesos-total"),
      liveMesosHr: $("live-mesos-hr"),
      liveItemsTotal: $("live-items-total"),
      liveItemsHr: $("live-items-hr"),
      liveItemsValue: $("live-items-value"),
      liveItemsValueHr: $("live-items-value-hr"),
      liveItemsBody: $("live-items-body"),
      liveItemsCount: $("live-items-count"),

      diagSize: $("diag-size"),
      diagMs: $("diag-ms"),
      diagExp: $("diag-exp"),
      diagLines: $("diag-lines"),
      diagPhase: $("diag-phase"),

      previewStyleLabel: $("preview-style-label"),
      btnPreviewPopout: $("btn-preview-popout"),
      overlayPreviewMount: $("overlay-preview-mount"),

      runsEmpty: $("runs-empty"),
      btnEmptyImport: $("btn-empty-import"),
      runsContent: $("runs-content"),
      runsFilterSpot: $("runs-filter-spot"),
      runsFilterCount: $("runs-filter-count"),
      btnRunsExport: $("btn-runs-export"),
      btnRunsImport: $("btn-runs-import"),
      runsImportFile: $("runs-import-file"),
      btnRunsClear: $("btn-runs-clear"),

      runsStatBest: $("runs-stat-best"),
      runsStatBestSpot: $("runs-stat-best-spot"),
      runsStatAvg: $("runs-stat-avg"),
      runsStatCount: $("runs-stat-count"),
      runsStatTime: $("runs-stat-time"),
      chartRunsBars: $("chart-runs-bars"),

      runsCompareSection: $("runs-compare-section"),
      compareTitle: $("compare-title"),
      btnCompareClear: $("btn-compare-clear"),
      compareThead: $("compare-thead"),
      compareTbody: $("compare-tbody"),
      compareLegend: $("compare-legend"),
      chartCompareLines: $("chart-compare-lines"),

      runsCompareHint: $("runs-compare-hint"),
      runsTable: $("runs-table"),
      runsTbody: $("runs-tbody"),

      runDetailEmpty: $("run-detail-empty"),
      runDetailBody: $("run-detail-body"),
      detailDate: $("detail-date"),
      btnDetailClose: $("btn-detail-close"),
      detailLabel: $("detail-label"),
      detailNote: $("detail-note"),
      btnDetailSave: $("btn-detail-save"),
      detailStats: $("detail-stats"),
      detailItemsCount: $("detail-items-count"),
      detailItemsList: $("detail-items-list"),
      btnDetailCsvItems: $("btn-detail-csv-items"),
      btnDetailCsvTimeline: $("btn-detail-csv-timeline"),
      btnDetailDelete: $("btn-detail-delete"),
      spotsTbody: $("spots-tbody"),

      settingsEmail: $("settings-email"),
      btnSettingsSignout: $("btn-settings-signout"),
      settingAutoPause: $("setting-auto-pause"),
      settingLevelCelebration: $("setting-level-celebration"),
      settingTheme: $("setting-theme"),
      settingOverlayStyle: $("setting-overlay-style"),
      settingOverlayCollapsed: $("setting-overlay-collapsed"),
      settingListRows: $("setting-list-rows"),
      settingListRowsVal: $("setting-list-rows-val"),
      settingItemSort: $("setting-item-sort"),
      settingBarFields: $("setting-bar-fields"),
      settingMainFields: $("setting-main-fields"),
      settingTopbarItems: $("setting-topbar-items"),
      settingCsvItems: $("setting-csv-items"),
      settingCsvTimeline: $("setting-csv-timeline"),

      toastContainer: $("toast-container"),
      celebrationOverlay: $("celebration-overlay")
    };
  }

  function tabFromHash() {
    const h = (window.location.hash || "").replace(/^#/, "");
    if (h === "runs") return "runs";
    if (h === "settings" || h.indexOf("settings-") === 0) return "settings";
    return "live";
  }

  function setActiveTab(tab, updateHash) {
    if (tab !== "live" && tab !== "runs" && tab !== "settings") tab = "live";
    activeTab = tab;

    for (let i = 0; i < els.tabButtons.length; i++) {
      const btn = els.tabButtons[i];
      const isCurrent = btn.dataset.tab === tab;
      btn.setAttribute("aria-selected", isCurrent ? "true" : "false");
      btn.tabIndex = isCurrent ? 0 : -1;
    }

    for (const key in els.tabPanels) {
      if (Object.prototype.hasOwnProperty.call(els.tabPanels, key)) {
        els.tabPanels[key].hidden = key !== tab;
      }
    }

    if (updateHash) {
      const currentHash = (window.location.hash || "").replace(/^#/, "");
      const keepSettingsAnchor = tab === "settings" && currentHash.indexOf("settings-") === 0;
      if (!keepSettingsAnchor && currentHash !== tab) {
        try {
          history.replaceState(null, "", "#" + tab);
        } catch (err) {
          window.location.hash = tab;
        }
      }
    }

    if (tab === "live") {
      lastSamplesKey = null;
      if (currentView) renderLiveCharts(currentView.samples || []);
    } else if (tab === "runs") {
      renderRunsTab();
    }
  }

  function ensurePreviewOverlay() {
    if (previewOverlay || !els.overlayPreviewMount) return;
    if (!window.MesoOverlay || typeof window.MesoOverlay.mount !== "function") return;
    previewOverlay = window.MesoOverlay.mount(els.overlayPreviewMount, actions, {
      onOpenSettings: function () {
        setActiveTab("settings", true);
      }
    });
  }

  function syncPreviewOverlay() {
    ensurePreviewOverlay();
    if (!previewOverlay || typeof previewOverlay.update !== "function") return;
    previewOverlay.update(currentView || DEFAULT_VIEW, currentSettings);
    fitPreview();
  }

  function fitPreview() {
    const mount = els.overlayPreviewMount;
    const content = mount.firstElementChild;
    if (!content || !mount.clientWidth) return;
    content.style.zoom = "";
    const wide = Math.max(content.scrollWidth, content.offsetWidth);
    const room = mount.clientWidth - 2;
    if (wide > room) content.style.zoom = String(room / wide);
  }

  function triggerCelebration() {
    const ov = els.celebrationOverlay;
    if (!ov) return;
    if (celebrationTimer) {
      clearTimeout(celebrationTimer);
      celebrationTimer = null;
    }
    ov.hidden = false;
    ov.classList.remove("is-active");
    void ov.offsetWidth;
    ov.classList.add("is-active");

    const ms = isReducedMotion() ? 1800 : 2500;
    celebrationTimer = setTimeout(function () {
      ov.classList.remove("is-active");
      ov.hidden = true;
      celebrationTimer = null;
    }, ms);
  }

  /* ==================== LIVE TAB RENDERING ==================== */

  let ghosts = { exp: null, mesos: null };          // the saved runs being raced (race.js)
  function renderLiveCharts(samples) {
    const list = Array.isArray(samples) ? samples : [];
    const last = list.length ? list[list.length - 1] : null;
    const key = list.length + ":" + (last ? [last.t, last.expPerHour, last.mesosPerHour].join(",") : "") +
      ":" + (ghosts.exp ? ghosts.exp.id : "") + ":" + (ghosts.mesos ? ghosts.mesos.id : "");
    if (key === lastSamplesKey) return;
    lastSamplesKey = key;

    drawLiveChart(els.chartLiveExp, els.chartLiveExpMeta, list, "expPerHour", "exp", ghosts.exp);
    drawLiveChart(els.chartLiveMesos, els.chartLiveMesosMeta, list, "mesosPerHour", "mesos", ghosts.mesos);
  }

  function drawLiveChart(box, metaEl, samples, field, kind, ghost) {
    if (!box) return;
    const pts = [];
    let rawMax = 0;
    for (let i = 0; i < samples.length; i++) {
      const s = samples[i];
      if (s && isNum(s.t) && isNum(s[field])) {
        pts.push({ t: s.t, v: s[field] });
        if (s[field] > rawMax) rawMax = s[field];
      }
    }

    if (pts.length === 0) {
      setText(metaEl, "");
      box.replaceChildren(el("div", "chart-empty", "Waiting for samples..."));
      return;
    }

    setText(metaEl, "Peak " + fmtRate(rawMax));
    // the best run's line over the same stretch of time
    const until = Math.max(15, pts[pts.length - 1].t);
    const past = ghost ? (ghost.samples || []).filter(function (s) { return s && isNum(s.t) && isNum(s[field]) && s.t <= until; }) : [];
    for (let i = 0; i < past.length; i++) if (past[i][field] > rawMax) rawMax = past[i][field];

    const w = Math.max(300, Math.round(box.clientWidth || 460));
    const h = 170;
    const padL = 52;
    const padR = 14;
    const padT = 12;
    const padB = 24;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const maxV = niceMax(rawMax);
    const maxT = Math.max(15, pts[pts.length - 1].t);

    const svg = svgEl("svg", {
      class: "chart-svg",
      viewBox: "0 0 " + w + " " + h,
      role: "img",
      "aria-label": kind === "exp" ? "EXP per hour over time" : "Mesos per hour over time"
    });

    const ticks = 4;
    for (let i = 0; i <= ticks; i++) {
      const ratio = i / ticks;
      const val = maxV * ratio;
      const y = padT + plotH * (1 - ratio);
      svg.appendChild(svgEl("line", {
        class: "chart-grid",
        x1: padL, y1: y.toFixed(1),
        x2: w - padR, y2: y.toFixed(1)
      }));
      const lbl = svgEl("text", {
        class: "chart-axis-label",
        x: padL - 7,
        y: (y + 3.5).toFixed(1),
        "text-anchor": "end"
      });
      lbl.textContent = fmtAxisVal(val);
      svg.appendChild(lbl);
    }

    const xTicks = [0, maxT / 2, maxT];
    for (let i = 0; i < xTicks.length; i++) {
      const x = padL + (xTicks[i] / maxT) * plotW;
      const anchor = i === 0 ? "start" : (i === 2 ? "end" : "middle");
      const lbl = svgEl("text", {
        class: "chart-axis-label",
        x: x.toFixed(1),
        y: h - 5,
        "text-anchor": anchor
      });
      lbl.textContent = fmtAxisTime(xTicks[i], maxT);
      svg.appendChild(lbl);
    }

    const coords = [];
    for (let i = 0; i < pts.length; i++) {
      const x = padL + (pts[i].t / maxT) * plotW;
      const y = padT + plotH * (1 - Math.max(0, pts[i].v) / maxV);
      coords.push({ x: x, y: y });
    }

    const baseY = padT + plotH;
    if (coords.length === 1) {
      const c = coords[0];
      const areaD = "M" + padL + "," + baseY + " L" + padL + "," + c.y.toFixed(1) +
        " L" + c.x.toFixed(1) + "," + c.y.toFixed(1) + " L" + c.x.toFixed(1) + "," + baseY + " Z";
      svg.appendChild(svgEl("path", { class: "chart-area-" + kind, d: areaD }));
      svg.appendChild(svgEl("path", {
        class: "chart-line-" + kind,
        d: "M" + padL + "," + c.y.toFixed(1) + " L" + c.x.toFixed(1) + "," + c.y.toFixed(1)
      }));
      svg.appendChild(svgEl("circle", {
        cx: c.x.toFixed(1), cy: c.y.toFixed(1), r: 3.5,
        fill: kind === "exp" ? "var(--exp)" : "var(--mesos)"
      }));
    } else {
      let lineD = "M" + coords[0].x.toFixed(1) + "," + coords[0].y.toFixed(1);
      for (let i = 1; i < coords.length; i++) {
        lineD += " L" + coords[i].x.toFixed(1) + "," + coords[i].y.toFixed(1);
      }
      const areaD = lineD +
        " L" + coords[coords.length - 1].x.toFixed(1) + "," + baseY +
        " L" + coords[0].x.toFixed(1) + "," + baseY + " Z";
      svg.appendChild(svgEl("path", { class: "chart-area-" + kind, d: areaD }));
      svg.appendChild(svgEl("path", { class: "chart-line-" + kind, d: lineD }));
    }

    if (past.length > 1) {
      svg.appendChild(svgEl("path", { class: "chart-ghost", d: past.map(function (s, i) {
        return (i ? "L" : "M") + (padL + (s.t / maxT) * plotW).toFixed(1) + "," + (padT + plotH * (1 - Math.max(0, s[field]) / maxV)).toFixed(1);
      }).join(" ") }));
    }

    box.replaceChildren(svg);
  }

  function renderSupplies(potions) {
    const slots = potions && Array.isArray(potions.slots) ? potions.slots : null;
    let key = potions === null ? "null" : "ok:";
    if (slots) {
      for (let i = 0; i < slots.length; i++) {
        key += slots[i].name + "|" + slots[i].used + "|" + slots[i].cost + ";";
      }
    }
    if (key === lastSuppliesKey) return;
    lastSuppliesKey = key;

    const frag = document.createDocumentFragment();
    if (slots && slots.length > 0) {
      for (let i = 0; i < slots.length; i++) {
        const s = slots[i];
        const row = el("div", "stat-row");
        row.appendChild(el("span", "stat-label", s.name || "Potion"));
        row.appendChild(el("span", "stat-qty", isNum(s.used) ? "x" + fmtInt(s.used) : ""));
        row.appendChild(el("span", "stat-val is-cost", fmtInt(s.cost)));
        frag.appendChild(row);
      }
    } else if (potions !== null) {
      frag.appendChild(el("div", "empty-inline", "No potions used yet."));
    }
    els.liveSuppliesList.replaceChildren(frag);
  }

  function sortItems(list, sortBy) {
    const copy = list.slice();
    copy.sort(function (a, b) {
      if (sortBy === "qty") {
        const d = (b.qty || 0) - (a.qty || 0);
        if (d !== 0) return d;
        return (b.lastT || 0) - (a.lastT || 0);
      }
      if (sortBy === "value") {
        const av = isNum(a.valueTotal) ? a.valueTotal : -1;
        const bv = isNum(b.valueTotal) ? b.valueTotal : -1;
        if (bv !== av) return bv - av;
        return (b.qty || 0) - (a.qty || 0);
      }
      if (sortBy === "name") {
        return String(a.name || "").localeCompare(String(b.name || ""));
      }
      const td = (b.lastT || 0) - (a.lastT || 0);
      if (td !== 0) return td;
      return String(a.name || "").localeCompare(String(b.name || ""));
    });
    return copy;
  }

  function renderLiveItems(list) {
    const items = Array.isArray(list) ? list : [];
    const sortBy = currentSettings.itemSort || "recent";
    const sorted = sortItems(items, sortBy);

    let key = sortBy + ":" + sorted.length + ":";
    for (let i = 0; i < sorted.length; i++) {
      const it = sorted[i];
      key += it.name + "|" + it.qty + "|" + it.valueTotal + "|" + (it.unknown ? 1 : 0) + "|" + it.lastT + ";";
    }
    if (key === lastItemsKey) return;
    lastItemsKey = key;

    const wrap = els.liveItemsBody.closest(".items-table-wrap");
    const prevScroll = wrap ? wrap.scrollTop : 0;

    const frag = document.createDocumentFragment();
    if (sorted.length === 0) {
      const tr = el("tr", "empty-row");
      const td = el("td", null, "No items picked up yet.");
      td.colSpan = 4;
      tr.appendChild(td);
      frag.appendChild(tr);
    } else {
      for (let i = 0; i < sorted.length; i++) {
        const it = sorted[i];
        const tr = el("tr", "item-row" + (it.unknown ? " is-unknown" : ""));
        tr.appendChild(el("td", "item-name", it.name || "Unknown item"));
        tr.appendChild(el("td", "num", fmtInt(it.qty)));
        tr.appendChild(el("td", "num", fmtInt(it.valueTotal)));
        tr.appendChild(el("td", "num", fmtClock(it.lastT)));
        frag.appendChild(tr);
      }
    }

    els.liveItemsBody.replaceChildren(frag);
    if (wrap) wrap.scrollTop = prevScroll;
    setText(els.liveItemsCount, sorted.length + (sorted.length === 1 ? " item type" : " item types"));
  }

  function renderLive(view) {
    const status = view.status || {};
    const phase = status.phase || "ready";
    const game = view.game || {};
    const exp = view.exp || {};
    const mesos = view.mesos || {};
    const items = view.items || {};
    const theoretical = view.theoretical || {};
    const capturing = Boolean(view.capturing);
    const running = Boolean(view.running);
    const durationS = isNum(view.durationS) ? view.durationS : 0;

    // Header status
    if (els.headerStatusDot.dataset.phase !== phase) {
      els.headerStatusDot.dataset.phase = phase;
    }
    setText(els.headerStatusText, status.message || phase);

    // Toolbar controls
    els.btnStart.hidden = capturing;
    els.btnStart.disabled = phase === "loading";
    els.btnStop.hidden = !capturing;

    els.btnToggle.disabled = !capturing;
    setText(els.btnToggle, capturing && !running ? "Resume" : "Pause");

    const hasRunData = capturing || durationS > 0 ||
      (isNum(exp.total) && exp.total > 0) ||
      (isNum(mesos.total) && mesos.total > 0) ||
      (isNum(items.pickedUp) && items.pickedUp > 0);
    els.btnReset.disabled = !hasRunData;
    if (!hasRunData && resetBtnConfirm) resetBtnConfirm();
    els.btnSaveRun.disabled = durationS <= 0;

    const where = view.map || {};
    setText(els.liveMapName, where.name || (!view.capturing ? "detected automatically" : where.located === false ? "minimap not visible" : "reading..."));

    // Guide & notice
    els.liveGuide.hidden = capturing;

    let noticeText = "";
    let noticeErr = false;
    if (phase === "error") {
      noticeText = status.message || "Capture error.";
      noticeErr = true;
    } else if (view.autoPaused) {
      noticeText = "Auto-paused after inactivity. Keep farming or click Resume to continue.";
    } else if (capturing && !running) {
      noticeText = "Tracking is paused.";
    } else if (phase === "looking") {
      noticeText = status.message || "Looking for MapleStory game window...";
    }
    els.liveNotice.hidden = !noticeText;
    if (noticeText) {
      setText(els.liveNotice, noticeText);
      els.liveNotice.classList.toggle("is-error", noticeErr);
    }

    // Headline KPIs
    setText(els.kpiExpHr, fmtRate(exp.perHour));
    setText(els.kpiExpSub, fmtInt(exp.total) + " gained");
    setText(els.kpiMesosHr, fmtRate(mesos.perHour));
    setText(els.kpiMesosSub, fmtInt(mesos.total) + " picked up");
    setText(els.kpiClock, fmtClock(durationS));
    setText(els.kpiKillsSub, fmtInt(exp.kills) + " kills");
    setText(els.kpiTtl, fmtTtl(exp.timeToLevelH));

    const pctClamped = isNum(game.expPct) ? Math.max(0, Math.min(100, game.expPct)) : 0;
    els.kpiLevelFill.style.width = pctClamped.toFixed(2) + "%";
    els.kpiLevelBar.setAttribute("aria-valuenow", pctClamped.toFixed(1));
    setText(els.kpiLevelSub, fmtPct(game.expPct) + " \u00b7 " + fmtPctHr(exp.pctPerHour));

    // Level-up celebration check
    if (isNum(game.expPct)) {
      if (
        currentSettings.levelUpCelebration &&
        capturing &&
        prevExpPct !== null &&
        prevExpPct > 90 &&
        game.expPct < 10
      ) {
        triggerCelebration();
      }
      prevExpPct = game.expPct;
    } else if (!capturing) {
      prevExpPct = null;
    }

    // Experience details
    setText(els.liveExpTotal, fmtInt(exp.total));
    setText(els.liveExpHr, fmtRate(exp.perHour));
    setText(els.livePctGained, fmtPct(exp.pctGained));
    setText(els.livePctHr, fmtPctHr(exp.pctPerHour));
    setText(els.liveTtl, fmtTtl(exp.timeToLevelH));
    let expBarText = DASH;
    if (isNum(game.expBar)) {
      expBarText = fmtInt(game.expBar) + (isNum(game.expPct) ? " (" + fmtPct(game.expPct) + ")" : "");
    } else if (isNum(game.expPct)) {
      expBarText = fmtPct(game.expPct);
    }
    setText(els.liveExpBar, expBarText);
    setText(els.liveKills, fmtInt(exp.kills));
    setText(els.liveKillsHr, fmtRate(exp.killsPerHour));

    // Supplies & net rate
    const allPricingNull = view.potions === null &&
      items.valueTotal === null &&
      theoretical.grossPerHour === null &&
      theoretical.netPerHour === null;
    els.livePricingNote.hidden = !allPricingNull;
    renderSupplies(view.potions);
    setText(els.livePotionCostHr, view.potions ? fmtRate(view.potions.costPerHour) : DASH);
    setText(els.liveGrossHr, fmtRate(theoretical.grossPerHour));
    setText(els.liveNetHr, fmtRate(theoretical.netPerHour));

    // Loot summary & items
    setText(els.liveMesosTotal, fmtInt(mesos.total));
    setText(els.liveMesosHr, fmtRate(mesos.perHour));
    setText(els.liveItemsTotal, fmtInt(items.pickedUp));
    setText(els.liveItemsHr, fmtRate(items.perHour));
    setText(els.liveItemsValue, fmtInt(items.valueTotal));
    setText(els.liveItemsValueHr, fmtRate(items.valuePerHour));
    renderLiveItems(items.list);

    // Diagnostics
    setText(els.diagSize, game.size || DASH);
    setText(els.diagMs, isNum(game.msPerFrame) ? game.msPerFrame.toFixed(1) + " ms" : DASH);
    setText(els.diagExp, expBarText);
    setText(els.diagLines, isNum(game.lines) ? fmtInt(game.lines) : "0");
    setText(els.diagPhase, phase);

    ghosts = window.MesoRace.update(view, allRuns);

    // Charts (only when live tab is visible so width is real)
    if (activeTab === "live") {
      renderLiveCharts(view.samples);
    }
  }

  /* ==================== PREVIOUS RUNS TAB ==================== */

  function getFilteredRuns() {
    const q = runFilter.trim().toLowerCase();
    if (!q) return allRuns.slice();
    return allRuns.filter(function (r) {
      return String(r.label || "Unnamed spot").toLowerCase().indexOf(q) !== -1;
    });
  }

  function sortRuns(runs) {
    const key = runSort.key;
    const mul = runSort.dir === "asc" ? 1 : -1;
    return runs.slice().sort(function (a, b) {
      if (key === "label") {
        const al = String(a.label || "").toLowerCase();
        const bl = String(b.label || "").toLowerCase();
        return al.localeCompare(bl) * mul;
      }
      if (key === "startedAt") {
        const at = Date.parse(a.startedAt) || 0;
        const bt = Date.parse(b.startedAt) || 0;
        return (at - bt) * mul;
      }
      const av = isNum(a[key]) ? a[key] : -Infinity;
      const bv = isNum(b[key]) ? b[key] : -Infinity;
      if (av === bv) return 0;
      if (av === -Infinity) return 1;
      if (bv === -Infinity) return -1;
      return (av - bv) * mul;
    });
  }

  function selectRun(id) {
    if (selectedRunId !== id && deleteRunConfirm) deleteRunConfirm();
    selectedRunId = id;
    renderRunsTab();
  }

  function toggleCompareRun(id) {
    const idx = comparedIds.indexOf(id);
    if (idx !== -1) {
      comparedIds.splice(idx, 1);
    } else {
      if (comparedIds.length >= 4) {
        MesoUI.toast("You can compare up to 4 runs at a time.");
        renderRunsTab();
        return;
      }
      comparedIds.push(id);
    }
    renderRunsTab();
  }

  function renderRunsTab() {
    // Update nav badge
    els.navRunsCount.hidden = allRuns.length === 0;
    setText(els.navRunsCount, allRuns.length);

    if (allRuns.length === 0) {
      els.runsEmpty.hidden = false;
      els.runsContent.hidden = true;
      return;
    }

    els.runsEmpty.hidden = true;
    els.runsContent.hidden = false;

    const filtered = getFilteredRuns();
    if (runFilter.trim()) {
      setText(els.runsFilterCount, "Showing " + filtered.length + " of " + allRuns.length + " runs");
    } else {
      setText(els.runsFilterCount, "");
    }

    renderRunsSummary(filtered);
    renderRunsBarChart(filtered);
    renderCompareSection();
    renderRunsTable(filtered);
    renderRunDetail();
    renderSpotsSummary(filtered);
  }

  function renderRunsSummary(runs) {
    let bestRun = null;
    let expSum = 0;
    let expCount = 0;
    let totalTime = 0;

    for (let i = 0; i < runs.length; i++) {
      const r = runs[i];
      totalTime += isNum(r.durationS) ? r.durationS : 0;
      if (isNum(r.expPerHour)) {
        expSum += r.expPerHour;
        expCount++;
        if (!bestRun || r.expPerHour > bestRun.expPerHour) {
          bestRun = r;
        }
      }
    }

    setText(els.runsStatBest, bestRun ? fmtRate(bestRun.expPerHour) : DASH);
    setText(els.runsStatBestSpot, bestRun ? (bestRun.label || "Unnamed spot") : DASH);
    setText(els.runsStatAvg, expCount > 0 ? fmtRate(expSum / expCount) : DASH);
    setText(els.runsStatCount, fmtInt(runs.length));
    setText(els.runsStatTime, fmtClock(totalTime));
  }

  function renderRunsBarChart(runs) {
    const box = els.chartRunsBars;
    if (!box) return;

    const chrono = runs.slice().sort(function (a, b) {
      return (Date.parse(a.startedAt) || 0) - (Date.parse(b.startedAt) || 0);
    });

    let rawMax = 0;
    for (let i = 0; i < chrono.length; i++) {
      if (isNum(chrono[i].expPerHour) && chrono[i].expPerHour > rawMax) {
        rawMax = chrono[i].expPerHour;
      }
    }

    if (chrono.length === 0 || rawMax <= 0) {
      box.replaceChildren(el("div", "chart-empty", "No EXP/hour figures to chart yet."));
      return;
    }

    const w = Math.max(360, Math.round(box.clientWidth || 760));
    const h = 185;
    const padL = 54;
    const padR = 14;
    const padT = 14;
    const padB = 28;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const maxV = niceMax(rawMax);

    const svg = svgEl("svg", {
      class: "chart-svg",
      viewBox: "0 0 " + w + " " + h,
      role: "img",
      "aria-label": "EXP per hour by saved run"
    });

    const ticks = 4;
    for (let i = 0; i <= ticks; i++) {
      const ratio = i / ticks;
      const y = padT + plotH * (1 - ratio);
      svg.appendChild(svgEl("line", {
        class: "chart-grid",
        x1: padL, y1: y.toFixed(1),
        x2: w - padR, y2: y.toFixed(1)
      }));
      const lbl = svgEl("text", {
        class: "chart-axis-label",
        x: padL - 7,
        y: (y + 3.5).toFixed(1),
        "text-anchor": "end"
      });
      lbl.textContent = fmtAxisVal(maxV * ratio);
      svg.appendChild(lbl);
    }

    const slotW = plotW / chrono.length;
    const barW = Math.max(6, Math.min(44, slotW * 0.68));
    const labelEvery = Math.max(1, Math.ceil(56 / slotW));

    for (let i = 0; i < chrono.length; i++) {
      const r = chrono[i];
      const val = isNum(r.expPerHour) ? Math.max(0, r.expPerHour) : 0;
      const barH = Math.max(2, (val / maxV) * plotH);
      const cx = padL + slotW * (i + 0.5);
      const x = cx - barW / 2;
      const y = padT + plotH - barH;

      let cls = "chart-bar";
      if (r.id === selectedRunId) cls += " is-selected";
      if (comparedIds.indexOf(r.id) !== -1) cls += " is-compared";

      const spotName = r.label || "Unnamed spot";
      const summaryText = spotName + " (" + fmtShortDate(r.startedAt) + "): " + fmtRate(r.expPerHour) + " EXP/hr";

      const rect = svgEl("rect", {
        class: cls,
        x: x.toFixed(1),
        y: y.toFixed(1),
        width: barW.toFixed(1),
        height: barH.toFixed(1),
        rx: 3,
        tabindex: 0,
        role: "button",
        "aria-label": summaryText
      });
      const title = svgEl("title");
      title.textContent = summaryText;
      rect.appendChild(title);

      (function (runId) {
        rect.addEventListener("click", function () {
          selectRun(runId);
        });
        rect.addEventListener("keydown", function (e) {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            selectRun(runId);
          }
        });
      })(r.id);

      svg.appendChild(rect);

      if (i % labelEvery === 0 || i === chrono.length - 1) {
        const lbl = svgEl("text", {
          class: "chart-bar-label",
          x: cx.toFixed(1),
          y: h - 7
        });
        lbl.textContent = fmtBarDate(r.startedAt);
        svg.appendChild(lbl);
      }
    }

    box.replaceChildren(svg);
  }

  function renderCompareSection() {
    const mapById = {};
    for (let i = 0; i < allRuns.length; i++) {
      mapById[allRuns[i].id] = allRuns[i];
    }
    const runs = [];
    for (let i = 0; i < comparedIds.length; i++) {
      if (mapById[comparedIds[i]]) runs.push(mapById[comparedIds[i]]);
    }

    if (runs.length === 0) {
      setText(els.runsCompareHint, "Tick 2 to 4 runs to compare");
    } else if (runs.length === 1) {
      setText(els.runsCompareHint, "Tick 1 more run to compare");
    } else {
      setText(els.runsCompareHint, runs.length + " of 4 runs selected for comparison");
    }

    if (runs.length < 2) {
      els.runsCompareSection.hidden = true;
      return;
    }

    els.runsCompareSection.hidden = false;
    setText(els.compareTitle, "Comparing " + runs.length + " runs");

    // Table header
    const headTr = el("tr");
    headTr.appendChild(el("th", null, "Metric"));
    for (let i = 0; i < runs.length; i++) {
      const th = el("th", "num");
      th.appendChild(el("span", "compare-swatch compare-series-" + i));
      th.appendChild(document.createTextNode((runs[i].label || "Unnamed spot") + " (" + fmtBarDate(runs[i].startedAt) + ")"));
      headTr.appendChild(th);
    }
    els.compareThead.replaceChildren(headTr);

    // Table rows
    const metrics = [
      { label: "EXP / hour", key: "expPerHour", fmt: fmtRate, delta: true },
      { label: "Level % / hour", key: "pctPerHour", fmt: fmtPctHr, delta: true },
      { label: "Mesos / hour", key: "mesosPerHour", fmt: fmtRate, delta: true },
      { label: "EXP gained", key: "exp", fmt: fmtInt, delta: true },
      { label: "Mesos picked up", key: "mesos", fmt: fmtInt, delta: true },
      { label: "Kills", key: "kills", fmt: fmtInt, delta: true },
      { label: "Items picked up", key: "itemsCount", fmt: fmtInt, delta: true },
      { label: "Duration", key: "durationS", fmt: fmtClock, delta: false }
    ];

    const bodyFrag = document.createDocumentFragment();
    for (let m = 0; m < metrics.length; m++) {
      const def = metrics[m];
      const tr = el("tr");
      tr.appendChild(el("td", "compare-metric", def.label));
      const baseVal = runs[0][def.key];

      for (let i = 0; i < runs.length; i++) {
        const val = runs[i][def.key];
        const td = el("td", "num");
        td.appendChild(document.createTextNode(def.fmt(val)));
        if (def.delta && i > 0 && isNum(val) && isNum(baseVal) && baseVal > 0) {
          const pct = Math.round(((val - baseVal) / baseVal) * 100);
          let cls = "delta delta-flat";
          let txt = "0%";
          if (pct > 0) {
            cls = "delta delta-up";
            txt = "+" + pct + "%";
          } else if (pct < 0) {
            cls = "delta delta-down";
            txt = pct + "%";
          }
          td.appendChild(el("span", cls, txt));
        }
        tr.appendChild(td);
      }
      bodyFrag.appendChild(tr);
    }
    els.compareTbody.replaceChildren(bodyFrag);

    // Legend
    const legFrag = document.createDocumentFragment();
    for (let i = 0; i < runs.length; i++) {
      const item = el("div", "legend-item");
      item.appendChild(el("span", "legend-line compare-series-" + i));
      item.appendChild(el("span", "legend-label", (runs[i].label || "Unnamed spot") + " \u00b7 " + fmtShortDate(runs[i].startedAt)));
      legFrag.appendChild(item);
    }
    els.compareLegend.replaceChildren(legFrag);

    renderCompareChart(runs);
  }

  function makeMarker(shape, x, y, fill) {
    if (shape === "square") {
      return svgEl("rect", {
        class: "compare-marker",
        x: (x - 3.5).toFixed(1),
        y: (y - 3.5).toFixed(1),
        width: 7, height: 7, fill: fill
      });
    }
    if (shape === "diamond") {
      const pts = [
        x.toFixed(1) + "," + (y - 4.5).toFixed(1),
        (x + 4.5).toFixed(1) + "," + y.toFixed(1),
        x.toFixed(1) + "," + (y + 4.5).toFixed(1),
        (x - 4.5).toFixed(1) + "," + y.toFixed(1)
      ].join(" ");
      return svgEl("polygon", { class: "compare-marker", points: pts, fill: fill });
    }
    if (shape === "triangle") {
      const pts = [
        x.toFixed(1) + "," + (y - 4.5).toFixed(1),
        (x + 4.5).toFixed(1) + "," + (y + 3.5).toFixed(1),
        (x - 4.5).toFixed(1) + "," + (y + 3.5).toFixed(1)
      ].join(" ");
      return svgEl("polygon", { class: "compare-marker", points: pts, fill: fill });
    }
    return svgEl("circle", {
      class: "compare-marker",
      cx: x.toFixed(1), cy: y.toFixed(1), r: 3.8, fill: fill
    });
  }

  function renderCompareChart(runs) {
    const box = els.chartCompareLines;
    if (!box) return;

    const series = [];
    let maxT = 0;
    let rawMax = 0;
    let hasAny = false;

    for (let i = 0; i < runs.length; i++) {
      const samples = Array.isArray(runs[i].samples) ? runs[i].samples : [];
      const pts = [];
      for (let j = 0; j < samples.length; j++) {
        const s = samples[j];
        if (s && isNum(s.t) && isNum(s.expPerHour)) {
          pts.push({ t: s.t, v: s.expPerHour });
          if (s.t > maxT) maxT = s.t;
          if (s.expPerHour > rawMax) rawMax = s.expPerHour;
          hasAny = true;
        }
      }
      series.push(pts);
    }

    if (!hasAny) {
      box.replaceChildren(el("div", "chart-empty", "No timeline samples recorded for the selected runs."));
      return;
    }

    const w = Math.max(360, Math.round(box.clientWidth || 760));
    const h = 220;
    const padL = 54;
    const padR = 16;
    const padT = 14;
    const padB = 26;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const maxV = niceMax(rawMax);
    const spanT = Math.max(15, maxT);

    const svg = svgEl("svg", {
      class: "chart-svg",
      viewBox: "0 0 " + w + " " + h,
      role: "img",
      "aria-label": "Comparison of EXP per hour over elapsed time"
    });

    for (let i = 0; i <= 4; i++) {
      const ratio = i / 4;
      const y = padT + plotH * (1 - ratio);
      svg.appendChild(svgEl("line", {
        class: "chart-grid",
        x1: padL, y1: y.toFixed(1),
        x2: w - padR, y2: y.toFixed(1)
      }));
      const lbl = svgEl("text", {
        class: "chart-axis-label",
        x: padL - 7,
        y: (y + 3.5).toFixed(1),
        "text-anchor": "end"
      });
      lbl.textContent = fmtAxisVal(maxV * ratio);
      svg.appendChild(lbl);
    }

    const xMarks = [0, spanT / 4, spanT / 2, (spanT * 3) / 4, spanT];
    for (let i = 0; i < xMarks.length; i++) {
      const x = padL + (xMarks[i] / spanT) * plotW;
      const anchor = i === 0 ? "start" : (i === xMarks.length - 1 ? "end" : "middle");
      const lbl = svgEl("text", {
        class: "chart-axis-label",
        x: x.toFixed(1),
        y: h - 6,
        "text-anchor": anchor
      });
      lbl.textContent = fmtAxisTime(xMarks[i], spanT);
      svg.appendChild(lbl);
    }

    for (let i = 0; i < series.length; i++) {
      const pts = series[i];
      if (pts.length === 0) continue;

      let d = "";
      const coords = [];
      for (let j = 0; j < pts.length; j++) {
        const x = padL + (pts[j].t / spanT) * plotW;
        const y = padT + plotH * (1 - Math.max(0, pts[j].v) / maxV);
        coords.push({ x: x, y: y });
        d += (j === 0 ? "M" : " L") + x.toFixed(1) + "," + y.toFixed(1);
      }

      if (coords.length >= 2) {
        svg.appendChild(svgEl("path", {
          class: "compare-line compare-line-" + i,
          d: d
        }));
      }

      const shape = COMPARE_MARKERS[i % COMPARE_MARKERS.length];
      const fill = SERIES_FILLS[i % SERIES_FILLS.length];
      const step = Math.max(1, Math.ceil(coords.length / 7));
      for (let j = 0; j < coords.length; j++) {
        if (j === 0 || j === coords.length - 1 || j % step === 0) {
          svg.appendChild(makeMarker(shape, coords[j].x, coords[j].y, fill));
        }
      }
    }

    box.replaceChildren(svg);
  }

  function updateSortHeaders() {
    const btns = els.runsTable.querySelectorAll(".th-sort");
    for (let i = 0; i < btns.length; i++) {
      const btn = btns[i];
      const active = btn.dataset.sort === runSort.key;
      btn.classList.toggle("is-asc", active && runSort.dir === "asc");
      btn.classList.toggle("is-desc", active && runSort.dir === "desc");
      const th = btn.parentElement;
      if (th) {
        if (active) {
          th.setAttribute("aria-sort", runSort.dir === "asc" ? "ascending" : "descending");
        } else {
          th.removeAttribute("aria-sort");
        }
      }
    }
  }

  function renderRunsTable(filtered) {
    updateSortHeaders();
    const sorted = sortRuns(filtered);

    let bestExpHr = 0;
    for (let i = 0; i < sorted.length; i++) {
      if (isNum(sorted[i].expPerHour) && sorted[i].expPerHour > bestExpHr) {
        bestExpHr = sorted[i].expPerHour;
      }
    }

    const frag = document.createDocumentFragment();
    if (sorted.length === 0) {
      const tr = el("tr", "empty-row");
      const td = el("td", null, "No saved runs match that hunting spot.");
      td.colSpan = 10;
      tr.appendChild(td);
      frag.appendChild(tr);
    } else {
      for (let i = 0; i < sorted.length; i++) {
        const r = sorted[i];
        const isSel = r.id === selectedRunId;
        const isCmp = comparedIds.indexOf(r.id) !== -1;

        const tr = el("tr", "run-row" + (isSel ? " is-selected" : "") + (isCmp ? " is-compared" : ""));
        tr.dataset.runId = r.id;

        const checkTd = el("td");
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.className = "run-check";
        cb.checked = isCmp;
        cb.setAttribute("aria-label", "Compare run " + (r.label || "Unnamed spot") + " on " + fmtShortDate(r.startedAt));
        (function (runId) {
          cb.addEventListener("click", function (e) {
            e.stopPropagation();
          });
          cb.addEventListener("change", function () {
            toggleCompareRun(runId);
          });
          tr.addEventListener("click", function () {
            selectRun(runId);
          });
        })(r.id);
        checkTd.appendChild(cb);
        tr.appendChild(checkTd);

        tr.appendChild(el("td", null, fmtShortDate(r.startedAt)));
        tr.appendChild(el("td", null, r.label || "Unnamed spot"));
        tr.appendChild(el("td", "num", fmtClock(r.durationS)));
        tr.appendChild(el("td", "num", fmtInt(r.exp)));

        const expTd = el("td", "num inline-bar-cell");
        expTd.appendChild(el("span", "inline-bar-val", fmtRate(r.expPerHour)));
        const track = el("div", "inline-bar-track");
        const fill = el("div", "inline-bar-fill");
        const pct = bestExpHr > 0 && isNum(r.expPerHour) ? Math.max(0, Math.min(100, (r.expPerHour / bestExpHr) * 100)) : 0;
        fill.style.width = pct.toFixed(1) + "%";
        track.appendChild(fill);
        expTd.appendChild(track);
        tr.appendChild(expTd);

        tr.appendChild(el("td", "num", fmtPctHr(r.pctPerHour)));
        tr.appendChild(el("td", "num", fmtRate(r.mesosPerHour)));
        tr.appendChild(el("td", "num", fmtInt(r.kills)));
        tr.appendChild(el("td", "num", fmtInt(r.itemsCount)));

        frag.appendChild(tr);
      }
    }
    els.runsTbody.replaceChildren(frag);
  }

  function renderRunDetail() {
    let run = null;
    if (selectedRunId) {
      for (let i = 0; i < allRuns.length; i++) {
        if (allRuns[i].id === selectedRunId) {
          run = allRuns[i];
          break;
        }
      }
    }

    if (!run) {
      selectedRunId = null;
      delete els.runDetailBody.dataset.stored;
      els.runDetailEmpty.hidden = false;
      els.runDetailBody.hidden = true;
      return;
    }

    els.runDetailEmpty.hidden = true;
    els.runDetailBody.hidden = false;
    setText(els.detailDate, fmtFullDate(run.startedAt));

    // only refill when another run is opened or the saved text changes, so typing is never wiped by a redraw
    const stored = JSON.stringify([run.id, run.label || "", run.note || ""]);
    if (els.runDetailBody.dataset.stored !== stored) {
      els.runDetailBody.dataset.stored = stored;
      els.detailLabel.value = run.label || "";
      els.detailNote.value = run.note || "";
    }

    const statPairs = [
      ["Duration", fmtClock(run.durationS)],
      ["EXP / hour", fmtRate(run.expPerHour)],
      ["EXP gained", fmtInt(run.exp)],
      ["Level % / hour", fmtPctHr(run.pctPerHour)],
      ["Mesos / hour", fmtRate(run.mesosPerHour)],
      ["Mesos", fmtInt(run.mesos)],
      ["Kills", fmtInt(run.kills)],
      ["Items", fmtInt(run.itemsCount)]
    ];

    const statsFrag = document.createDocumentFragment();
    for (let i = 0; i < statPairs.length; i++) {
      const box = el("div", "detail-stat");
      box.appendChild(el("span", "detail-stat-label", statPairs[i][0]));
      box.appendChild(el("span", "detail-stat-val", statPairs[i][1]));
      statsFrag.appendChild(box);
    }
    els.detailStats.replaceChildren(statsFrag);

    const items = Array.isArray(run.items) ? run.items.slice().sort(function (a, b) {
      return (b.qty || 0) - (a.qty || 0);
    }) : [];
    setText(els.detailItemsCount, items.length + (items.length === 1 ? " type" : " types"));

    const itemsFrag = document.createDocumentFragment();
    if (items.length === 0) {
      itemsFrag.appendChild(el("div", "empty-inline", "No items recorded."));
    } else {
      for (let i = 0; i < items.length; i++) {
        const row = el("div", "detail-item-row");
        row.appendChild(el("span", "detail-item-name", items[i].name || "Unknown item"));
        row.appendChild(el("span", "detail-item-qty", "x" + fmtInt(items[i].qty)));
        itemsFrag.appendChild(row);
      }
    }
    els.detailItemsList.replaceChildren(itemsFrag);
  }

  function renderSpotsSummary(runs) {
    const bySpot = {};
    for (let i = 0; i < runs.length; i++) {
      const r = runs[i];
      const name = String(r.label || "").trim() || "Unnamed spot";
      if (!bySpot[name]) {
        bySpot[name] = { name: name, count: 0, expSum: 0, expCount: 0, best: null, time: 0 };
      }
      const g = bySpot[name];
      g.count++;
      g.time += isNum(r.durationS) ? r.durationS : 0;
      if (isNum(r.expPerHour)) {
        g.expSum += r.expPerHour;
        g.expCount++;
        if (g.best === null || r.expPerHour > g.best) g.best = r.expPerHour;
      }
    }

    const groups = [];
    for (const k in bySpot) {
      if (Object.prototype.hasOwnProperty.call(bySpot, k)) {
        const g = bySpot[k];
        g.avg = g.expCount > 0 ? g.expSum / g.expCount : null;
        groups.push(g);
      }
    }

    groups.sort(function (a, b) {
      const aa = isNum(a.avg) ? a.avg : -1;
      const ba = isNum(b.avg) ? b.avg : -1;
      if (ba !== aa) return ba - aa;
      const ab = isNum(a.best) ? a.best : -1;
      const bb = isNum(b.best) ? b.best : -1;
      if (bb !== ab) return bb - ab;
      return a.name.localeCompare(b.name);
    });

    const topAvg = groups.length > 0 && isNum(groups[0].avg) ? groups[0].avg : 0;
    const frag = document.createDocumentFragment();

    if (groups.length === 0) {
      const tr = el("tr", "empty-row");
      const td = el("td", null, "No hunting spots to summarise.");
      td.colSpan = 6;
      tr.appendChild(td);
      frag.appendChild(tr);
    } else {
      for (let i = 0; i < groups.length; i++) {
        const g = groups[i];
        const tr = el("tr", "spot-row");
        tr.appendChild(el("td", "spot-rank", i + 1));
        tr.appendChild(el("td", null, g.name));
        tr.appendChild(el("td", "num", fmtInt(g.count)));

        const avgTd = el("td", "num inline-bar-cell");
        avgTd.appendChild(el("span", "inline-bar-val", fmtRate(g.avg)));
        const track = el("div", "inline-bar-track");
        const fill = el("div", "inline-bar-fill");
        const pct = topAvg > 0 && isNum(g.avg) ? Math.max(0, Math.min(100, (g.avg / topAvg) * 100)) : 0;
        fill.style.width = pct.toFixed(1) + "%";
        track.appendChild(fill);
        avgTd.appendChild(track);
        tr.appendChild(avgTd);

        tr.appendChild(el("td", "num", fmtRate(g.best)));
        tr.appendChild(el("td", "num", fmtClock(g.time)));
        frag.appendChild(tr);
      }
    }
    els.spotsTbody.replaceChildren(frag);
  }

  /* ==================== SETTINGS TAB ==================== */

  function applySettingsToDom(s) {
    // Theme
    document.documentElement.dataset.theme = s.theme || "day";

    // Preview header label & mount class
    const isBar = s.overlayStyle === "bar";
    setText(els.previewStyleLabel, isBar ? "Top bar" : "Panel");
    els.overlayPreviewMount.classList.toggle("is-bar", isBar);

    // Live tab item sort sync
    if (els.liveItemSort.value !== s.itemSort) {
      els.liveItemSort.value = s.itemSort;
    }

    // Gameplay
    if (document.activeElement !== els.settingAutoPause) {
      els.settingAutoPause.value = String(isNum(s.autoPauseS) ? s.autoPauseS : 60);
    }
    els.settingLevelCelebration.checked = Boolean(s.levelUpCelebration);

    // Display radios
    const themeRadios = els.settingTheme.querySelectorAll('input[name="setting-theme"]');
    for (let i = 0; i < themeRadios.length; i++) {
      themeRadios[i].checked = themeRadios[i].value === s.theme;
    }
    const styleRadios = els.settingOverlayStyle.querySelectorAll('input[name="setting-overlay-style"]');
    for (let i = 0; i < styleRadios.length; i++) {
      styleRadios[i].checked = styleRadios[i].value === s.overlayStyle;
    }

    // Overlay panel
    els.settingOverlayCollapsed.checked = Boolean(s.overlayCollapsed);
    els.settingListRows.value = String(isNum(s.listRows) ? s.listRows : 6);
    setText(els.settingListRowsVal, els.settingListRows.value);
    els.settingItemSort.value = s.itemSort || "recent";

    const barSet = {};
    const barArr = Array.isArray(s.barFields) ? s.barFields : [];
    for (let i = 0; i < barArr.length; i++) barSet[barArr[i]] = true;
    const barInputs = els.settingBarFields.querySelectorAll("input[data-bar-field]");
    for (let i = 0; i < barInputs.length; i++) {
      barInputs[i].checked = Boolean(barSet[barInputs[i].dataset.barField]);
    }

    const mainSet = {};
    const mainArr = Array.isArray(s.mainFields) ? s.mainFields : [];
    for (let i = 0; i < mainArr.length; i++) mainSet[mainArr[i]] = true;
    const mainInputs = els.settingMainFields.querySelectorAll("input[data-main-field]");
    for (let i = 0; i < mainInputs.length; i++) {
      mainInputs[i].checked = Boolean(mainSet[mainInputs[i].dataset.mainField]);
    }

    // Top bar reorder list
    renderTopBarSettings(Array.isArray(s.topBarItems) ? s.topBarItems : []);

    // Run saving
    els.settingCsvItems.checked = Boolean(s.csvItems);
    els.settingCsvTimeline.checked = Boolean(s.csvTimeline);
  }

  function renderTopBarSettings(enabledKeys) {
    const labelByKey = {};
    for (let i = 0; i < TOP_BAR_CATALOG.length; i++) {
      labelByKey[TOP_BAR_CATALOG[i].key] = TOP_BAR_CATALOG[i].label;
    }

    const enabled = [];
    const seen = {};
    for (let i = 0; i < enabledKeys.length; i++) {
      const k = enabledKeys[i];
      if (labelByKey[k] && !seen[k]) {
        enabled.push(k);
        seen[k] = true;
      }
    }

    const ordered = [];
    for (let i = 0; i < enabled.length; i++) {
      ordered.push({ key: enabled[i], label: labelByKey[enabled[i]], enabled: true, idx: i });
    }
    for (let i = 0; i < TOP_BAR_CATALOG.length; i++) {
      const item = TOP_BAR_CATALOG[i];
      if (!seen[item.key]) {
        ordered.push({ key: item.key, label: item.label, enabled: false, idx: -1 });
      }
    }

    const frag = document.createDocumentFragment();
    for (let i = 0; i < ordered.length; i++) {
      const entry = ordered[i];
      const row = el("div", "reorder-row" + (entry.enabled ? " is-enabled" : ""));

      const cbId = "topbar-item-" + entry.key;
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.id = cbId;
      cb.className = "reorder-check";
      cb.checked = entry.enabled;

      const lbl = el("label", "reorder-label", entry.label);
      lbl.htmlFor = cbId;

      const btns = el("div", "reorder-btns");
      const upBtn = el("button", "btn-icon", "\u25b2");
      upBtn.type = "button";
      upBtn.setAttribute("aria-label", "Move " + entry.label + " up");
      upBtn.disabled = !entry.enabled || entry.idx <= 0;

      const downBtn = el("button", "btn-icon", "\u25bc");
      downBtn.type = "button";
      downBtn.setAttribute("aria-label", "Move " + entry.label + " down");
      downBtn.disabled = !entry.enabled || entry.idx >= enabled.length - 1;

      (function (itemKey, itemIdx) {
        cb.addEventListener("change", function () {
          const next = enabled.slice();
          const pos = next.indexOf(itemKey);
          if (cb.checked) {
            if (pos === -1) next.push(itemKey);
          } else {
            if (pos !== -1) next.splice(pos, 1);
          }
          if (actions.setSetting) actions.setSetting("topBarItems", next);
        });
        upBtn.addEventListener("click", function () {
          if (itemIdx <= 0) return;
          const next = enabled.slice();
          const tmp = next[itemIdx - 1];
          next[itemIdx - 1] = next[itemIdx];
          next[itemIdx] = tmp;
          if (actions.setSetting) actions.setSetting("topBarItems", next);
        });
        downBtn.addEventListener("click", function () {
          if (itemIdx < 0 || itemIdx >= enabled.length - 1) return;
          const next = enabled.slice();
          const tmp = next[itemIdx + 1];
          next[itemIdx + 1] = next[itemIdx];
          next[itemIdx] = tmp;
          if (actions.setSetting) actions.setSetting("topBarItems", next);
        });
      })(entry.key, entry.idx);

      btns.appendChild(upBtn);
      btns.appendChild(downBtn);
      row.appendChild(cb);
      row.appendChild(lbl);
      row.appendChild(btns);
      frag.appendChild(row);
    }

    els.settingTopbarItems.replaceChildren(frag);
  }

  /* ==================== EVENT WIRING ==================== */

  function wireEvents() {
    // Login form
    els.loginForm.addEventListener("submit", function (e) {
      e.preventDefault();
      const email = els.loginEmail.value.trim();
      const key = els.loginKey.value.trim();
      if (!email) {
        setText(els.loginMessage, "Enter your account email.");
        els.loginMessage.classList.add("is-error");
        els.loginEmail.focus();
        return;
      }
      if (!key) {
        setText(els.loginMessage, "Enter your licence key.");
        els.loginMessage.classList.add("is-error");
        els.loginKey.focus();
        return;
      }
      els.loginMessage.classList.remove("is-error");
      if (actions.login) actions.login(email, key);
    });

    // Tabs + keyboard navigation
    for (let i = 0; i < els.tabButtons.length; i++) {
      (function (idx) {
        const btn = els.tabButtons[idx];
        btn.addEventListener("click", function () {
          setActiveTab(btn.dataset.tab, true);
        });
        btn.addEventListener("keydown", function (e) {
          let nextIdx = -1;
          if (e.key === "ArrowRight") nextIdx = (idx + 1) % els.tabButtons.length;
          else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + els.tabButtons.length) % els.tabButtons.length;
          else if (e.key === "Home") nextIdx = 0;
          else if (e.key === "End") nextIdx = els.tabButtons.length - 1;
          if (nextIdx !== -1) {
            e.preventDefault();
            const target = els.tabButtons[nextIdx];
            setActiveTab(target.dataset.tab, true);
            target.focus();
          }
        });
      })(i);
    }

    window.addEventListener("hashchange", function () {
      const next = tabFromHash();
      if (next !== activeTab) setActiveTab(next, false);
    });

    // Sign out buttons
    els.btnHeaderSignout.addEventListener("click", function () {
      if (actions.signOut) actions.signOut();
    });
    els.btnSettingsSignout.addEventListener("click", function () {
      if (actions.signOut) actions.signOut();
    });

    // Live toolbar
    els.btnStart.addEventListener("click", function () {
      if (actions.start) actions.start();
    });
    els.btnStop.addEventListener("click", function () {
      if (actions.stop) actions.stop();
    });
    els.btnToggle.addEventListener("click", function () {
      if (actions.toggle) actions.toggle();
    });
    resetBtnConfirm = wireTwoStep(els.btnReset, function () {
      if (actions.reset) actions.reset();
    });
    els.btnSaveRun.addEventListener("click", function () {
      if (actions.saveRun) actions.saveRun();
    });
    els.btnPopout.addEventListener("click", function () {
      if (actions.popOut) actions.popOut();
    });
    els.btnPreviewPopout.addEventListener("click", function () {
      if (actions.popOut) actions.popOut();
    });
    els.btnReport.addEventListener("click", function () {
      if (actions.saveReport) actions.saveReport();
    });

    // Live item sort
    els.liveItemSort.addEventListener("change", function () {
      const val = els.liveItemSort.value;
      currentSettings.itemSort = val;
      if (actions.setSetting) actions.setSetting("itemSort", val);
      if (currentView && currentView.items) renderLiveItems(currentView.items.list);
    });

    // Previous runs toolbar & table
    els.runsFilterSpot.addEventListener("input", function () {
      runFilter = els.runsFilterSpot.value;
      renderRunsTab();
    });
    els.btnRunsExport.addEventListener("click", function () {
      if (actions.exportRuns) actions.exportRuns();
    });
    const openImport = function () {
      els.runsImportFile.click();
    };
    els.btnRunsImport.addEventListener("click", openImport);
    els.btnEmptyImport.addEventListener("click", openImport);
    els.runsImportFile.addEventListener("change", function () {
      const file = els.runsImportFile.files && els.runsImportFile.files[0];
      els.runsImportFile.value = "";
      if (!file) return;
      if (typeof file.text === "function") {
        file.text().then(function (txt) {
          if (actions.importRuns) actions.importRuns(txt);
        }, function () {
          MesoUI.toast("Could not read that file.");
        });
      } else {
        const reader = new FileReader();
        reader.onload = function () {
          if (actions.importRuns) actions.importRuns(String(reader.result || ""));
        };
        reader.onerror = function () {
          MesoUI.toast("Could not read that file.");
        };
        reader.readAsText(file);
      }
    });

    clearRunsConfirm = wireTwoStep(els.btnRunsClear, function () {
      comparedIds = [];
      selectedRunId = null;
      if (actions.clearRuns) actions.clearRuns();
    });

    els.btnCompareClear.addEventListener("click", function () {
      comparedIds = [];
      renderRunsTab();
    });

    const sortBtns = els.runsTable.querySelectorAll(".th-sort");
    for (let i = 0; i < sortBtns.length; i++) {
      sortBtns[i].addEventListener("click", function (e) {
        const key = e.currentTarget.dataset.sort;
        if (runSort.key === key) {
          runSort.dir = runSort.dir === "asc" ? "desc" : "asc";
        } else {
          runSort.key = key;
          runSort.dir = key === "label" ? "asc" : "desc";
        }
        renderRunsTab();
      });
    }

    // Run detail drawer
    els.btnDetailClose.addEventListener("click", function () {
      selectRun(null);
    });
    function saveRunDetail() {
      if (!selectedRunId || !actions.updateRun) return;
      actions.updateRun(selectedRunId, {
        label: els.detailLabel.value.trim(),
        note: els.detailNote.value.trim()
      });
    }
    els.btnDetailSave.addEventListener("click", saveRunDetail);
    els.detailLabel.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        saveRunDetail();
      }
    });
    els.btnDetailCsvItems.addEventListener("click", function () {
      if (selectedRunId && actions.exportRunCsv) actions.exportRunCsv(selectedRunId, "items");
    });
    els.btnDetailCsvTimeline.addEventListener("click", function () {
      if (selectedRunId && actions.exportRunCsv) actions.exportRunCsv(selectedRunId, "timeline");
    });
    deleteRunConfirm = wireTwoStep(els.btnDetailDelete, function () {
      if (!selectedRunId) return;
      const id = selectedRunId;
      selectedRunId = null;
      comparedIds = comparedIds.filter(function (cid) { return cid !== id; });
      if (actions.deleteRun) actions.deleteRun(id);
    });

    // Settings controls
    els.settingAutoPause.addEventListener("change", function () {
      let val = parseInt(els.settingAutoPause.value, 10);
      if (!Number.isFinite(val) || val < 0) val = 0;
      if (val > 3600) val = 3600;
      els.settingAutoPause.value = String(val);
      if (actions.setSetting) actions.setSetting("autoPauseS", val);
    });
    els.settingLevelCelebration.addEventListener("change", function () {
      if (actions.setSetting) actions.setSetting("levelUpCelebration", els.settingLevelCelebration.checked);
    });
    els.settingTheme.addEventListener("change", function (e) {
      if (e.target && e.target.name === "setting-theme" && actions.setSetting) {
        actions.setSetting("theme", e.target.value);
      }
    });
    els.settingOverlayStyle.addEventListener("change", function (e) {
      if (e.target && e.target.name === "setting-overlay-style" && actions.setSetting) {
        actions.setSetting("overlayStyle", e.target.value);
      }
    });
    els.settingOverlayCollapsed.addEventListener("change", function () {
      if (actions.setSetting) actions.setSetting("overlayCollapsed", els.settingOverlayCollapsed.checked);
    });
    els.settingListRows.addEventListener("input", function () {
      const val = parseInt(els.settingListRows.value, 10);
      setText(els.settingListRowsVal, val);
      if (actions.setSetting) actions.setSetting("listRows", val);
    });
    els.settingItemSort.addEventListener("change", function () {
      if (actions.setSetting) actions.setSetting("itemSort", els.settingItemSort.value);
    });
    els.settingBarFields.addEventListener("change", function () {
      const inputs = els.settingBarFields.querySelectorAll("input[data-bar-field]");
      const picked = [];
      for (let i = 0; i < inputs.length; i++) {
        if (inputs[i].checked) picked.push(inputs[i].dataset.barField);
      }
      if (actions.setSetting) actions.setSetting("barFields", picked);
    });
    els.settingMainFields.addEventListener("change", function () {
      const inputs = els.settingMainFields.querySelectorAll("input[data-main-field]");
      const picked = [];
      for (let i = 0; i < inputs.length; i++) {
        if (inputs[i].checked) picked.push(inputs[i].dataset.mainField);
      }
      if (actions.setSetting) actions.setSetting("mainFields", picked);
    });
    els.settingCsvItems.addEventListener("change", function () {
      if (actions.setSetting) actions.setSetting("csvItems", els.settingCsvItems.checked);
    });
    els.settingCsvTimeline.addEventListener("change", function () {
      if (actions.setSetting) actions.setSetting("csvTimeline", els.settingCsvTimeline.checked);
    });

    // Redraw SVG charts on window resize so viewBox matches width
    window.addEventListener("resize", function () {
      if (resizeTimer) clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        resizeTimer = null;
        if (els.appShell.hidden) return;
        if (activeTab === "live" && currentView) {
          lastSamplesKey = null;
          renderLiveCharts(currentView.samples || []);
        } else if (activeTab === "runs" && allRuns.length > 0) {
          renderRunsTab();
        }
      }, 150);
    });
  }

  /* ==================== PUBLIC API ==================== */

  const MesoUI = {
    init: function (opts) {
      actions = (opts && opts.actions) || {};
      if (!initialized) {
        cacheElements();
        wireEvents();
        initialized = true;
      }
      applySettingsToDom(currentSettings);
    },

    showLogin: function (message) {
      els.loginScreen.hidden = false;
      els.appShell.hidden = true;
      els.loginSubmit.disabled = false;
      els.loginEmail.disabled = false;
      els.loginKey.disabled = false;
      setText(els.loginSubmit, "Sign in");
      const msg = message || "";
      setText(els.loginMessage, msg);
      els.loginMessage.classList.toggle("is-error", Boolean(msg));
    },

    setBusy: function (isBusy, message) {
      const busy = Boolean(isBusy);
      els.loginSubmit.disabled = busy;
      els.loginEmail.disabled = busy;
      els.loginKey.disabled = busy;
      setText(els.loginSubmit, busy ? "Signing in..." : "Sign in");
      if (message !== undefined) {
        const msg = message || "";
        setText(els.loginMessage, msg);
        els.loginMessage.classList.toggle("is-error", !busy && Boolean(msg));
      }
    },

    showApp: function (info) {
      const email = (info && info.email) || "";
      els.loginScreen.hidden = true;
      els.appShell.hidden = false;
      setText(els.headerEmail, email);
      setText(els.settingsEmail, email || DASH);
      setActiveTab(tabFromHash(), false);
      syncPreviewOverlay();
      if (activeTab === "live" && currentView) {
        lastSamplesKey = null;
        renderLiveCharts(currentView.samples || []);
      }
    },

    setSettings: function (settings) {
      currentSettings = Object.assign({}, DEFAULT_SETTINGS, settings || {});
      if (initialized) {
        applySettingsToDom(currentSettings);
        if (currentView && currentView.items) {
          renderLiveItems(currentView.items.list);
        }
        syncPreviewOverlay();
      }
    },

    setHistory: function (runs) {
      allRuns = Array.isArray(runs) ? runs.slice() : [];
      const validIds = {};
      for (let i = 0; i < allRuns.length; i++) validIds[allRuns[i].id] = true;
      comparedIds = comparedIds.filter(function (id) { return Boolean(validIds[id]); });
      if (selectedRunId && !validIds[selectedRunId]) selectedRunId = null;

      if (initialized) {
        renderRunsTab();
      }
    },

    render: function (view) {
      if (!view) return;
      currentView = view;
      if (!initialized) return;
      renderLive(view);
      syncPreviewOverlay();
    },

    toast: function (text) {
      if (!initialized || !els.toastContainer || !text) return;
      while (els.toastContainer.children.length >= 3) {
        els.toastContainer.removeChild(els.toastContainer.firstChild);
      }
      const node = el("div", "toast", text);
      els.toastContainer.appendChild(node);
      requestAnimationFrame(function () {
        node.classList.add("is-visible");
      });
      setTimeout(function () {
        node.classList.remove("is-visible");
        setTimeout(function () {
          if (node.parentNode) node.parentNode.removeChild(node);
        }, 220);
      }, 3000);
    }
  };

  window.MesoUI = MesoUI;
})();