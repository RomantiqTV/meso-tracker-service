(function (global) {
  "use strict";

  var STYLE_ID = "mo-overlay-styles";
  var SVG_NS = "http://www.w3.org/2000/svg";

  var BAR_FIELD_ORDER = [
    "net_per_hour",
    "gross_per_hour",
    "exp_per_hour",
    "mesos_per_hour",
    "items_per_hour",
    "potion_cost_per_hour",
    "kills_per_hour"
  ];

  var BAR_FIELD_META = {
    net_per_hour: { label: "Net / hour", tone: "net" },
    gross_per_hour: { label: "Gross / hour", tone: "gold" },
    exp_per_hour: { label: "EXP / hour", tone: "blue" },
    mesos_per_hour: { label: "Mesos / hour", tone: "gold" },
    items_per_hour: { label: "Items / hour", tone: "ink" },
    potion_cost_per_hour: { label: "Potion cost / hour", tone: "red" },
    kills_per_hour: { label: "Kills / hour", tone: "ink" }
  };

  var ALL_MAIN_FIELDS = [
    "exp_gained",
    "kills",
    "exp_per_hour",
    "level_pct_per_hour",
    "time_to_level",
    "mesos_picked_up",
    "mesos_per_hour",
    "items_picked_up",
    "item_value_npc",
    "item_list",
    "supplies_detail",
    "potion_cost_per_hour",
    "gross_per_hour",
    "net_per_hour"
  ];

  var DEFAULT_TOP_BAR_ITEMS = [
    "brand",
    "status",
    "exp_block",
    "time_to_level",
    "loot_block",
    "net_hr",
    "btn_pause",
    "btn_reset",
    "btn_settings"
  ];

  var TOP_BAR_WIDTHS = {
    brand: 106,
    status: 126,
    exp_block: 92,
    loot_block: 112,
    potion_hr: 76,
    net_hr: 78,
    gross_hr: 80,
    exp_hr: 78,
    mesos_hr: 80,
    items_hr: 70,
    kills_hr: 68,
    exp_gained: 74,
    kills: 54,
    mesos_total: 76,
    items_total: 62,
    level_pct_hr: 74,
    time_to_level: 70,
    timer: 74,
    map: 110,
    btn_pause: 62,
    btn_reset: 56,
    btn_settings: 28
  };

  var SORT_ORDER = ["recent", "value", "qty", "name"];
  var SORT_LABELS = {
    recent: "sort: newest",
    value: "sort: value",
    qty: "sort: qty",
    name: "sort: A-Z"
  };

  var VALID_THEMES = {
    day: true,
    night: true,
    slime: true,
    pink_bean: true
  };
  if (global.MesoThemes) global.MesoThemes.ids.forEach(function (id) { VALID_THEMES[id] = true; });

  function resolveAssetUrl(relPath) {
    try {
      return new URL(relPath, global.location.href).href;
    } catch (e) {
      return relPath;
    }
  }

  function buildStylesheet() {
    var fredokaUrl = resolveAssetUrl("../assets/fonts/fredoka.woff2");
    var nunitoUrl = resolveAssetUrl("../assets/fonts/nunito.woff2");
    var lilitaUrl = resolveAssetUrl("../assets/fonts/lilita-one.woff2");
    var barlowUrl = resolveAssetUrl("../assets/fonts/barlow-condensed-800-italic.woff2");

    return [
      '@font-face{font-family:"Fredoka";src:url("' + fredokaUrl + '") format("woff2");font-weight:300 700;font-style:normal;font-display:swap;}',
      '@font-face{font-family:"Nunito";src:url("' + nunitoUrl + '") format("woff2");font-weight:200 1000;font-style:normal;font-display:swap;}',
      '@font-face{font-family:"Barlow Condensed";src:url("' + barlowUrl + '") format("woff2");font-weight:800;font-style:italic;font-display:swap;}',
      '@font-face{font-family:"Lilita One";src:url("' + lilitaUrl + '") format("woff2");font-weight:400;font-style:normal;font-display:swap;}',

      ".mo-root,.mo-root *{box-sizing:border-box;}",
      ".mo-root{font-family:'Nunito',sans-serif;font-size:12px;line-height:1.2;color:var(--mo-ink);user-select:none;-webkit-user-select:none;display:inline-block;position:relative;}",
      ".mo-notice{position:absolute;left:8px;right:8px;bottom:8px;z-index:20;padding:6px 8px;border-radius:8px;background:#2fbe6e;color:#fff;font-weight:800;text-align:center;pointer-events:none;}",

      /* Themes */
      ".mo-theme-day{--mo-outer:#7a3b0c;--mo-edge-hi:#ffb347;--mo-frame-top:#ffe6bd;--mo-frame-bot:#e8801c;--mo-title-ink:#3b1d06;--mo-parch:#fff4dc;--mo-parch-edge:#e3b46a;--mo-parch-hi:#fffbee;--mo-ink:#3b1d06;--mo-muted:#74553a;--mo-head:#d9701a;--mo-green:#1f8a3a;--mo-red:#c23a2a;--mo-blue:#2b78b8;--mo-gold:#f0ae1a;--mo-gold-dk:#a86a08;--mo-strip:#ffe7b8;--mo-strip-edge:#e3b46a;--mo-sky-top:#69c3fb;--mo-sky-bot:#aadcff;--mo-shade:#2b78b8;--mo-warn:#fff2a8;--mo-btn-or-top:#ffc65c;--mo-btn-or-bot:#e8801c;--mo-btn-or-bd:#7a3b0c;--mo-btn-or-tx:#fff;--mo-row-alt:rgba(168,106,8,0.08);}",
      ".mo-theme-night{--mo-outer:#1a1530;--mo-edge-hi:#6a5fd6;--mo-frame-top:#2e2650;--mo-frame-bot:#413a6e;--mo-title-ink:#eae6ff;--mo-parch:#231d3f;--mo-parch-edge:#4a4178;--mo-parch-hi:#2d2650;--mo-ink:#e8e4ff;--mo-muted:#9a91c4;--mo-head:#a99bff;--mo-green:#5fd98a;--mo-red:#ff7a6e;--mo-blue:#6fb8ff;--mo-gold:#f0ae1a;--mo-gold-dk:#a86a08;--mo-strip:#342a5e;--mo-strip-edge:#4a4178;--mo-sky-top:#0c0a1e;--mo-sky-bot:#211a3d;--mo-shade:#120e26;--mo-warn:#4a4178;--mo-btn-or-top:#9b8fff;--mo-btn-or-bot:#5c4fd1;--mo-btn-or-bd:#2e2650;--mo-btn-or-tx:#fff;--mo-row-alt:rgba(255,255,255,0.05);}",
      ".mo-theme-slime{--mo-outer:#1f5c1a;--mo-edge-hi:#9ee84a;--mo-frame-top:#dff3c8;--mo-frame-bot:#6fbf3a;--mo-title-ink:#1c3d10;--mo-parch:#eefbe0;--mo-parch-edge:#a7d978;--mo-parch-hi:#f8ffef;--mo-ink:#1c3d10;--mo-muted:#54793f;--mo-head:#3f9a2a;--mo-green:#2f8f2f;--mo-red:#c23a2a;--mo-blue:#2b78b8;--mo-gold:#c7e45a;--mo-gold-dk:#5c8a1f;--mo-strip:#d4f2ae;--mo-strip-edge:#a7d978;--mo-sky-top:#bdf27e;--mo-sky-bot:#e6ffcf;--mo-shade:#3f9a2a;--mo-warn:#f3ffcf;--mo-btn-or-top:#b6f05a;--mo-btn-or-bot:#5fa82a;--mo-btn-or-bd:#2e5c14;--mo-btn-or-tx:#fff;--mo-row-alt:rgba(63,154,42,0.08);}",
      ".mo-theme-pink_bean{--mo-outer:#9c3f6b;--mo-edge-hi:#ffb3d6;--mo-frame-top:#ffe1f0;--mo-frame-bot:#ff8fc0;--mo-title-ink:#6b2142;--mo-parch:#fff0f7;--mo-parch-edge:#f4b8d6;--mo-parch-hi:#fff8fb;--mo-ink:#6b2142;--mo-muted:#b1688f;--mo-head:#e8578f;--mo-green:#1f8a3a;--mo-red:#c23a2a;--mo-blue:#2b78b8;--mo-gold:#ffd36e;--mo-gold-dk:#c98a2a;--mo-strip:#ffd6ea;--mo-strip-edge:#f4b8d6;--mo-sky-top:#ffc9e3;--mo-sky-bot:#ffeaf5;--mo-shade:#e8578f;--mo-warn:#ffeaf5;--mo-btn-or-top:#ffaed6;--mo-btn-or-bot:#ef6fab;--mo-btn-or-bd:#9c3f6b;--mo-btn-or-tx:#fff;--mo-row-alt:rgba(232,87,143,0.08);}",

      global.MesoThemes ? global.MesoThemes.overlayCss() : "",

      /* Panel Frame */
      ".mo-panel{width:344px;border:3px solid var(--mo-outer);border-radius:12px;background:var(--mo-frame-bot);overflow:hidden;position:relative;box-shadow:inset 0 1px 0 rgba(255,255,255,0.35);}",

      /* Title Bar */
      ".mo-titlebar{height:28px;padding:0 6px;display:flex;align-items:center;gap:6px;background:linear-gradient(to bottom,var(--mo-edge-hi),var(--mo-frame-bot));border-bottom:1px solid var(--mo-outer);box-shadow:inset 0 1px 0 rgba(255,255,255,0.4);}",
      ".mo-coin{width:16px;height:16px;border-radius:50%;background:var(--mo-gold);border:2px solid var(--mo-gold-dk);display:inline-flex;align-items:center;justify-content:center;font-family:'Fredoka',sans-serif;font-size:9px;font-weight:700;color:var(--mo-title-ink);flex-shrink:0;line-height:1;}",
      ".mo-title{font-family:'Barlow Condensed','Fredoka',sans-serif;font-size:17px;font-weight:800;font-style:italic;text-transform:uppercase;color:var(--mo-title-ink);letter-spacing:0.04em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:1;}",
      ".mo-title b,.mo-bar-brand-txt b{font-weight:800;color:#fff;text-shadow:-1px -1px 0 var(--mo-outer),1px -1px 0 var(--mo-outer),-1px 1px 0 var(--mo-outer),1px 1px 0 var(--mo-outer);}",
      ".mo-title-btns{display:flex;align-items:center;gap:4px;flex-shrink:0;}",

      /* Chunky Buttons */
      ".mo-btn{appearance:none;-webkit-appearance:none;display:inline-flex;align-items:center;justify-content:center;border-radius:6px;border:1px solid transparent;font-family:'Fredoka',sans-serif;font-size:12px;font-weight:600;line-height:1;padding:0 6px;cursor:pointer;position:relative;box-shadow:inset 0 1px 0 rgba(255,255,255,0.45);transition:filter 0.1s ease;outline:none;white-space:nowrap;}",
      ".mo-btn:hover{filter:brightness(1.08);}",
      ".mo-btn:active{filter:brightness(0.95);transform:translateY(0.5px);}",
      ".mo-btn-orange{background:linear-gradient(to bottom,var(--mo-btn-or-top),var(--mo-btn-or-bot));border-color:var(--mo-btn-or-bd);color:var(--mo-btn-or-tx);text-shadow:0 1px 0 rgba(0,0,0,0.35);}",
      ".mo-btn-blue{background:linear-gradient(to bottom,#8fd4ff,#3a9be0);border-color:#1f5f94;color:#fff;text-shadow:0 1px 0 #1f5f94;}",
      ".mo-btn-red{background:linear-gradient(to bottom,#ff9a8a,#d63a2a);border-color:#7d1f15;color:#fff;text-shadow:0 1px 0 #7d1f15;}",
      ".mo-btn-green{background:linear-gradient(to bottom,#9ce08a,#3a9a3a);border-color:#1f5a1f;color:#fff;text-shadow:0 1px 0 #1f5a1f;}",
      ".mo-btn-gray{background:linear-gradient(to bottom,#fff3d6,#e8cf9e);border-color:#7a3b0c;color:#4a2306;text-shadow:0 1px 0 rgba(255,255,255,0.6);}",
      ".mo-btn-sm{height:16px;border-radius:4px;font-size:10px;font-weight:700;padding:0;}",
      ".mo-btn-rec{width:44px;}",
      ".mo-btn-paused{width:56px;}",
      ".mo-btn-icon{width:22px;font-size:13px;}",

      /* Map Strip */
      ".mo-mapstrip{height:40px;padding:0 10px;display:flex;align-items:center;justify-content:space-between;gap:8px;background:linear-gradient(to bottom,var(--mo-sky-top),var(--mo-sky-bot));border-bottom:1px solid var(--mo-outer);}",
      ".mo-map-left{min-width:0;flex:1;display:flex;flex-direction:column;justify-content:center;gap:1px;}",
      ".mo-map-sub{font-family:'Nunito',sans-serif;font-size:10px;font-weight:700;color:#fff;text-shadow:0 1px 0 var(--mo-shade),1px 1px 0 var(--mo-shade);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
      ".mo-map-name{font-family:'Fredoka',sans-serif;font-size:14px;font-weight:700;color:#fff;text-shadow:0 1px 0 var(--mo-shade),1px 1px 0 var(--mo-shade);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
      ".mo-clock{font-family:'Fredoka',sans-serif;font-size:17px;font-weight:700;font-variant-numeric:tabular-nums;color:#fff;text-shadow:0 1px 0 var(--mo-shade),1px 1px 0 var(--mo-shade);flex-shrink:0;letter-spacing:0.2px;}",
      ".mo-clock-paused{color:var(--mo-warn);}",

      /* Compact Bar Rows */
      ".mo-barfields{background:var(--mo-parch);border-bottom:1px solid var(--mo-outer);}",
      ".mo-panel.mo-collapsed .mo-barfields{border-bottom:none;}",
      ".mo-barfield-row{height:17px;padding:0 12px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--mo-parch-edge);}",
      ".mo-barfield-row:last-child{border-bottom:none;}",
      ".mo-barfield-lbl{font-family:'Nunito',sans-serif;font-size:11px;font-weight:700;color:var(--mo-ink);}",
      ".mo-barfield-val{font-family:'Fredoka',sans-serif;font-size:12px;font-weight:700;font-variant-numeric:tabular-nums;}",

      /* Parchment Body */
      ".mo-body-wrap{padding:4px;background:var(--mo-frame-bot);}",
      ".mo-parch{background:var(--mo-parch);border:1px solid var(--mo-parch-edge);border-radius:9px;box-shadow:inset 0 0 0 1px var(--mo-parch-hi);padding:2px 0 6px 0;}",

      /* Monsters here: a column beside the panel, as tall as the panel */
      ".mo-root.mo-with-mobs{display:inline-flex;align-items:stretch;}",
      ".mo-mobs{position:relative;width:240px;margin-left:4px;flex-shrink:0;background:var(--mo-frame-bot);border-radius:9px;}",
      ".mo-mobs-scroll{position:absolute;top:4px;right:4px;bottom:4px;left:4px;overflow-y:auto;background:var(--mo-parch);border:1px solid var(--mo-parch-edge);border-radius:7px;padding:4px 7px;scrollbar-width:thin;}",
      ".mo-mobs-title{font-family:'Nunito',sans-serif;font-size:10px;font-weight:800;letter-spacing:0.35px;color:var(--mo-head);text-transform:uppercase;padding:1px 0 3px 0;}",
      ".mo-mob{font-family:'Fredoka',sans-serif;font-size:12px;font-weight:700;color:var(--mo-ink);border-top:1px solid var(--mo-parch-edge);margin-top:4px;padding:3px 0 1px 0;}",
      ".mo-drop{display:flex;gap:5px;height:14px;align-items:center;font-family:'Nunito',sans-serif;font-size:10px;font-weight:700;color:var(--mo-ink);font-variant-numeric:tabular-nums;}",
      ".mo-drop-name{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
      ".mo-drop-rate{min-width:38px;text-align:right;color:var(--mo-muted);}",
      ".mo-drop-val{min-width:42px;text-align:right;color:var(--mo-gold-dk);}",
      ".mo-drop.mo-high .mo-drop-name{color:var(--mo-red);font-weight:800;}",
      ".mo-drop.mo-picked .mo-drop-name::before{content:'\\2713  ';}",
      ".mo-mobs-none{font-family:'Nunito',sans-serif;font-size:11px;font-weight:600;color:var(--mo-muted);padding-top:4px;}",

      /* Section Header */
      ".mo-sec-hdr{height:20px;position:relative;display:flex;align-items:center;padding:0 10px;}",
      ".mo-sec-line{position:absolute;left:10px;right:10px;top:50%;height:1px;background:var(--mo-parch-edge);}",
      ".mo-sec-lbl{position:relative;margin-left:6px;padding:0 5px;background:var(--mo-parch);font-family:'Nunito',sans-serif;font-size:10px;font-weight:800;letter-spacing:0.35px;color:var(--mo-head);text-transform:uppercase;}",

      /* Metric Rows */
      ".mo-row.mo-mobkill-row{height:15px;font-size:11px;padding-left:28px;}",
      ".mo-mobkill-row .mo-row-lbl,.mo-mobkill-row .mo-val{font-size:11px;opacity:.8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
      ".mo-row{height:17px;padding:0 18px;display:flex;align-items:center;justify-content:space-between;gap:6px;}",
      ".mo-row-lbl{font-family:'Nunito',sans-serif;font-size:12px;font-weight:700;color:var(--mo-ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
      ".mo-row-right{display:flex;align-items:baseline;justify-content:flex-end;gap:5px;flex-shrink:0;}",
      ".mo-val{font-family:'Fredoka',sans-serif;font-size:12.5px;font-weight:600;font-variant-numeric:tabular-nums;color:var(--mo-ink);}",
      ".mo-val-big{font-size:14px;font-weight:700;}",
      ".mo-val-net{font-size:18px;font-weight:700;line-height:1;}",
      ".mo-val-sub{font-family:'Nunito',sans-serif;font-size:10px;font-weight:700;color:var(--mo-muted);font-variant-numeric:tabular-nums;}",

      /* Tones */
      ".mo-c-ink{color:var(--mo-ink);}",
      ".mo-c-blue{color:var(--mo-blue);}",
      ".mo-c-gold{color:var(--mo-gold-dk);}",
      ".mo-c-green{color:var(--mo-green);}",
      ".mo-c-red{color:var(--mo-red);}",
      ".mo-c-muted{color:var(--mo-muted);}",

      /* Item List */
      ".mo-items-hdr{height:18px;margin:2px 10px 2px 10px;display:flex;align-items:center;justify-content:space-between;gap:6px;}",
      ".mo-items-title{font-family:'Nunito',sans-serif;font-size:10px;font-weight:800;color:var(--mo-head);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
      ".mo-sort-btn{width:70px;height:15px;border-radius:4px;font-family:'Nunito',sans-serif;font-size:10px;font-weight:800;padding:0 4px;}",
      ".mo-items-box{margin:0 10px;background:var(--mo-parch-hi);border:1px solid var(--mo-parch-edge);border-radius:5px;display:flex;overflow:hidden;position:relative;}",
      ".mo-items-view{flex:1;min-width:0;overflow-y:auto;overflow-x:hidden;scrollbar-width:none;}",
      ".mo-items-view::-webkit-scrollbar{display:none;}",
      ".mo-items-empty{height:100%;display:flex;align-items:center;justify-content:center;font-family:'Nunito',sans-serif;font-size:10px;font-weight:600;color:var(--mo-muted);padding:0 8px;}",
      ".mo-item-row{height:15px;padding:0 5px;display:flex;align-items:center;gap:4px;}",
      ".mo-item-row:nth-child(even){background:var(--mo-row-alt);}",
      ".mo-item-name{flex:1;min-width:0;max-width:150px;font-family:'Nunito',sans-serif;font-size:10px;font-weight:700;color:var(--mo-ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
      ".mo-item-row.mo-unknown .mo-item-name{color:var(--mo-red);}",
      ".mo-item-qty{min-width:34px;text-align:right;font-family:'Nunito',sans-serif;font-size:10px;font-weight:800;color:var(--mo-ink);font-variant-numeric:tabular-nums;flex-shrink:0;}",
      ".mo-item-val{min-width:44px;text-align:right;font-family:'Fredoka',sans-serif;font-size:10px;font-weight:600;color:var(--mo-gold-dk);font-variant-numeric:tabular-nums;flex-shrink:0;}",

      /* Custom 11px Scrollbar */
      ".mo-sb{width:11px;flex-shrink:0;background:var(--mo-strip);border-left:1px solid var(--mo-parch-edge);display:flex;flex-direction:column;}",
      ".mo-sb-btn{width:100%;height:11px;padding:0;border:none;background:var(--mo-strip);color:var(--mo-ink);display:flex;align-items:center;justify-content:center;cursor:pointer;flex-shrink:0;}",
      ".mo-sb-btn:hover{filter:brightness(0.94);}",
      ".mo-sb-track{flex:1;position:relative;cursor:pointer;min-height:12px;}",
      ".mo-sb-thumb{position:absolute;left:1px;right:1px;top:0;min-height:14px;background:linear-gradient(to right,#69beff,#3a9be0);border:1px solid #1f5f94;border-radius:2px;cursor:grab;}",
      ".mo-sb-thumb:active{cursor:grabbing;}",
      ".mo-items-foot{height:14px;margin:1px 10px 0 10px;display:flex;align-items:center;justify-content:flex-end;}",
      ".mo-items-range{font-family:'Nunito',sans-serif;font-size:10px;font-weight:700;color:var(--mo-muted);font-variant-numeric:tabular-nums;}",

      /* Supplies */
      ".mo-sup-null{padding:1px 18px 2px 18px;font-family:'Nunito',sans-serif;font-size:10px;font-weight:600;color:var(--mo-muted);}",
      ".mo-slot-row{height:17px;padding:0 18px;display:flex;align-items:center;gap:6px;}",
      ".mo-slot-name{flex:1;min-width:0;font-family:'Nunito',sans-serif;font-size:12px;font-weight:700;color:var(--mo-ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
      ".mo-slot-used{min-width:42px;text-align:right;font-family:'Nunito',sans-serif;font-size:11px;font-weight:800;color:var(--mo-ink);font-variant-numeric:tabular-nums;}",
      ".mo-slot-cost{min-width:54px;text-align:right;font-family:'Fredoka',sans-serif;font-size:12px;font-weight:700;color:var(--mo-red);font-variant-numeric:tabular-nums;}",

      /* Totals Card */
      ".mo-totals{margin:5px 8px 0 8px;background:var(--mo-parch-hi);border:2px solid var(--mo-gold-dk);border-radius:9px;padding:3px 10px;display:flex;flex-direction:column;justify-content:center;}",
      ".mo-totals-both{min-height:62px;}",
      ".mo-totals-one{min-height:40px;}",
      ".mo-tot-row{display:flex;align-items:center;justify-content:space-between;gap:8px;}",
      ".mo-tot-lbl{font-family:'Nunito',sans-serif;font-size:12px;font-weight:800;color:var(--mo-ink);}",
      ".mo-tot-sub{font-family:'Nunito',sans-serif;font-size:10px;font-weight:600;color:var(--mo-muted);margin-top:-1px;line-height:1.1;}",
      ".mo-tot-div{border-top:1px dashed var(--mo-parch-edge);margin:3px 0;}",

      /* Diagnostics Strip */
      ".mo-diag{height:16px;padding:0 8px;background:var(--mo-strip);border-top:1px solid var(--mo-strip-edge);border-bottom:1px solid var(--mo-outer);display:flex;align-items:center;}",
      ".mo-diag-txt{font-family:'Nunito',sans-serif;font-size:10px;font-weight:700;color:var(--mo-ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums;}",

      /* Bottom Button Row */
      ".mo-btnrow{height:32px;padding:4px 8px;background:var(--mo-frame-bot);display:flex;align-items:center;gap:5px;position:relative;}",
      ".mo-btn-main{height:24px;}",
      ".mo-btn-pause{width:66px;}",
      ".mo-btn-reset{width:66px;}",
      ".mo-btn-save{width:84px;}",
      ".mo-btn-gear{width:22px;height:24px;padding:0;margin-left:auto;margin-right:4px;}",
      ".mo-btn-armed{animation:mo-pulse 0.6s ease-in-out infinite alternate;}",
      "@keyframes mo-pulse{from{filter:brightness(1);}to{filter:brightness(1.16);}}",
      ".mo-beat{animation:mo-beat 1.8s ease-out infinite;}",
      "@keyframes mo-beat{0%{box-shadow:0 0 0 0 rgba(255,170,30,0.9);}13%{box-shadow:0 0 0 6px rgba(255,170,30,0);}18%{box-shadow:0 0 0 0 rgba(255,170,30,0.7);}34%{box-shadow:0 0 0 8px rgba(255,170,30,0);}100%{box-shadow:0 0 0 0 rgba(255,170,30,0);}}",

      /* Resize Grip */
      ".mo-grip{position:absolute;right:2px;bottom:2px;width:10px;height:10px;pointer-events:none;opacity:0.9;}",

      /* Wide Top Bar Mode */
      ".mo-bar{height:46px;border:3px solid var(--mo-outer);border-radius:11px;background:linear-gradient(to bottom,var(--mo-edge-hi),var(--mo-frame-bot));padding:3px;display:inline-flex;align-items:stretch;box-shadow:inset 0 1px 0 rgba(255,255,255,0.35);}",
      ".mo-bar-inner{background:rgba(30,15,5,0.72);border-radius:7px;padding:0 8px;display:flex;align-items:center;gap:0;height:100%;}",
      ".mo-bar-sep{width:1px;height:24px;background:rgba(255,255,255,0.16);margin:0 7px;flex-shrink:0;}",
      ".mo-bar-item{display:flex;align-items:center;flex-shrink:0;}",
      ".mo-bar-col{display:flex;flex-direction:column;justify-content:center;line-height:1.1;}",
      ".mo-bar-brand{display:flex;align-items:center;gap:5px;}",
      ".mo-bar-brand-txt{font-family:'Barlow Condensed','Fredoka',sans-serif;font-size:15px;font-weight:800;font-style:italic;text-transform:uppercase;color:var(--mo-title-ink);letter-spacing:0.04em;white-space:nowrap;}",
      ".mo-bar-lbl{font-family:'Nunito',sans-serif;font-size:9px;font-weight:800;color:#e8d3b0;letter-spacing:0.35px;text-transform:uppercase;white-space:nowrap;}",
      ".mo-bar-val{font-family:'Fredoka',sans-serif;font-size:13px;font-weight:700;color:#ffffff;font-variant-numeric:tabular-nums;white-space:nowrap;}",
      ".mo-bar-val-big{font-size:15px;}",
      ".mo-bar-sub{font-family:'Nunito',sans-serif;font-size:10px;font-weight:700;color:#e8d3b0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:112px;}",
      ".mo-bar-status-top{display:flex;align-items:center;gap:5px;}",
      ".mo-bar-dot{width:7px;height:7px;border-radius:50%;flex-shrink:0;}",
      ".mo-bar-dot-rec{background:#79e08e;box-shadow:0 0 4px #79e08e;}",
      ".mo-bar-dot-paused{background:#ffd24d;box-shadow:0 0 4px #ffd24d;}",
      ".mo-bar-loot-vals{display:flex;align-items:baseline;gap:6px;}",
      ".mo-bar-btn{height:24px;font-size:11px;padding:0 8px;}",
      ".mo-bar-gear{width:24px;height:24px;padding:0;}",
      ".mo-bar-close{width:20px;height:20px;font-size:12px;margin-left:6px;padding:0;}",
      ".mo-b-white{color:#ffffff;}",
      ".mo-b-label{color:#e8d3b0;}",
      ".mo-b-gold{color:#ffc83d;}",
      ".mo-b-blue{color:#7cc8ff;}",
      ".mo-b-green{color:#79e08e;}",
      ".mo-b-red{color:#ff7a6a;}",
      ".mo-b-amber{color:#ffd24d;}",

      ".mo-hidden{display:none !important;}"
    ].join("\n");
  }

  // "MesoTracker", lettered like the page's title bar
  function wordmark(doc, cls) {
    var mark = createEl(doc, "span", cls, "Meso");
    mark.appendChild(createEl(doc, "b", "", "Tracker"));
    return mark;
  }

  function ensureStyles(doc) {
    if (!doc) return;
    if (!doc.getElementById(STYLE_ID)) {
      var style = doc.createElement("style");
      style.id = STYLE_ID;
      var css = buildStylesheet();
      if (doc !== global.document) {
        // the pop-out is a real window, white unless told otherwise: its body carries the theme class too, so the space around the panel matches
        css += "\nhtml,body{margin:0;padding:0;}\nhtml{overflow:auto;scrollbar-width:none;}\nbody{min-height:100vh;background:var(--mo-parch);}";
      }
      style.textContent = css;
      (doc.head || doc.documentElement).appendChild(style);
    }
  }

  function addCommas(intVal) {
    var neg = intVal < 0;
    var s = String(Math.abs(intVal));
    var out = s.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return neg ? "-" + out : out;
  }

  function fmtInt(n) {
    if (n === null || n === undefined || !isFinite(n)) return "–";
    return addCommas(Math.round(n));
  }

  function fmtRate(n) {
    if (n === null || n === undefined || !isFinite(n)) return "–";
    if (Math.abs(n) >= 10000000) {
      return (n / 1000000).toFixed(2) + "M";
    }
    return addCommas(Math.round(n));
  }

  function fmtPct(n) {
    if (n === null || n === undefined || !isFinite(n)) return "–";
    return n.toFixed(2) + "%";
  }

  function pad2(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function fmtClock(durationS) {
    var s = (durationS === null || durationS === undefined || !isFinite(durationS) || durationS < 0)
      ? 0
      : Math.floor(durationS);
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var sec = s % 60;
    return pad2(h) + ":" + pad2(m) + ":" + pad2(sec);
  }

  function fmtTTL(hours) {
    if (hours === null || hours === undefined || !isFinite(hours) || hours < 0) return "–";
    if (hours >= 99) return "99h+";
    var totalMin = Math.round(hours * 60);
    var h = Math.floor(totalMin / 60);
    if (h >= 99) return "99h+";
    var m = totalMin % 60;
    return h + "h " + pad2(m) + "m";
  }

  function normalizeSettings(raw) {
    var s = raw || {};
    var theme = VALID_THEMES[s.theme] ? s.theme : "day";
    var style = s.overlayStyle === "bar" ? "bar" : "panel";
    var collapsed = Boolean(s.overlayCollapsed);
    var barFields = Array.isArray(s.barFields) ? s.barFields : ["net_per_hour"];
    var mainFields = Array.isArray(s.mainFields) ? s.mainFields : ALL_MAIN_FIELDS;
    var topBarItems = Array.isArray(s.topBarItems) ? s.topBarItems : DEFAULT_TOP_BAR_ITEMS;
    var listRows = typeof s.listRows === "number" && isFinite(s.listRows)
      ? Math.max(3, Math.min(20, Math.round(s.listRows)))
      : 6;
    var itemSort = SORT_LABELS[s.itemSort] ? s.itemSort : "recent";

    return {
      theme: theme,
      overlayMonsters: s.overlayMonsters !== false,
      overlayStyle: style,
      overlayCollapsed: collapsed,
      animations: s.animations !== false,
      barFields: barFields,
      mainFields: mainFields,
      topBarItems: topBarItems,
      listRows: listRows,
      itemSort: itemSort
    };
  }

  function normalizeView(raw) {
    var v = raw || {};
    return {
      status: v.status || { phase: "ready", message: "" },
      capturing: Boolean(v.capturing),
      notice: String(v.notice || ""),
      running: v.running !== false,
      autoPaused: Boolean(v.autoPaused),
      runLabel: typeof v.runLabel === "string" ? v.runLabel : "",
      durationS: typeof v.durationS === "number" ? v.durationS : 0,
      game: v.game || {},
      exp: v.exp || {},
      mesos: v.mesos || {},
      items: v.items || { list: [] },
      potions: v.potions || null,
      theoretical: v.theoretical || {},
      monsters: v.monsters || null,
      map: v.map || {}
    };
  }

  function makeFieldSet(arr) {
    var map = {};
    for (var i = 0; i < arr.length; i++) {
      map[arr[i]] = true;
    }
    return map;
  }

  function createEl(doc, tag, className, text) {
    var el = doc.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function createSvgEl(doc, tag, attrs) {
    var el = doc.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (var k in attrs) {
        if (Object.prototype.hasOwnProperty.call(attrs, k)) {
          el.setAttribute(k, attrs[k]);
        }
      }
    }
    return el;
  }

  function createGearIcon(doc) {
    var svg = createSvgEl(doc, "svg", {
      viewBox: "0 0 16 16",
      width: "13",
      height: "13",
      "aria-hidden": "true"
    });
    svg.appendChild(createSvgEl(doc, "path", {
      fill: "currentColor",
      d: "M6.5 1.2h3l.4 1.8c.4.1.8.3 1.2.5l1.6-.9 2.1 2.1-.9 1.6c.2.4.4.8.5 1.2l1.8.4v3l-1.8.4c-.1.4-.3.8-.5 1.2l.9 1.6-2.1 2.1-1.6-.9c-.4.2-.8.4-1.2.5l-.4 1.8h-3l-.4-1.8c-.4-.1-.8-.3-1.2-.5l-1.6.9-2.1-2.1.9-1.6c-.2-.4-.4-.8-.5-1.2L.2 9.5v-3L2 6.1c.1-.4.3-.8.5-1.2l-.9-1.6 2.1-2.1 1.6.9c.4-.2.8-.4 1.2-.5l.4-1.8zM8 5.4A2.6 2.6 0 1 0 8 10.6 2.6 2.6 0 0 0 8 5.4z"
    }));
    return svg;
  }

  function createArrowIcon(doc, dir) {
    var svg = createSvgEl(doc, "svg", {
      viewBox: "0 0 8 8",
      width: "7",
      height: "7",
      "aria-hidden": "true"
    });
    var pts = dir === "up" ? "4,2 7,6 1,6" : "1,2 7,2 4,6";
    svg.appendChild(createSvgEl(doc, "polygon", {
      fill: "currentColor",
      points: pts
    }));
    return svg;
  }

  function createGripIcon(doc) {
    var svg = createSvgEl(doc, "svg", {
      viewBox: "0 0 10 10",
      width: "10",
      height: "10",
      "aria-hidden": "true"
    });
    svg.setAttribute("class", "mo-grip");
    var lines = [
      [3, 9, 9, 3],
      [6, 9, 9, 6],
      [0, 9, 9, 0]
    ];
    for (var i = 0; i < lines.length; i++) {
      svg.appendChild(createSvgEl(doc, "line", {
        x1: String(lines[i][0]),
        y1: String(lines[i][1]),
        x2: String(lines[i][2]),
        y2: String(lines[i][3]),
        stroke: "var(--mo-gold)",
        "stroke-width": "1.2",
        "stroke-linecap": "round"
      }));
    }
    return svg;
  }

  function setText(el, text) {
    if (el && el.textContent !== text) {
      el.textContent = text;
    }
  }

  function setHidden(el, hidden) {
    if (!el) return;
    if (hidden) {
      el.classList.add("mo-hidden");
    } else {
      el.classList.remove("mo-hidden");
    }
  }

  function getBarFieldValue(key, v) {
    if (key === "net_per_hour") {
      var net = v.theoretical.netPerHour;
      return { text: fmtRate(net), neg: net !== null && net !== undefined && net < 0 };
    }
    if (key === "gross_per_hour") return { text: fmtRate(v.theoretical.grossPerHour) };
    if (key === "exp_per_hour") return { text: fmtRate(v.exp.perHour) };
    if (key === "mesos_per_hour") return { text: fmtRate(v.mesos.perHour) };
    if (key === "items_per_hour") return { text: fmtRate(v.items.perHour) };
    if (key === "potion_cost_per_hour") {
      return { text: v.potions ? fmtRate(v.potions.costPerHour) : "–" };
    }
    if (key === "kills_per_hour") return { text: fmtRate(v.exp.killsPerHour) };
    return { text: "–" };
  }

  function sortItems(list, mode) {
    if (!Array.isArray(list) || list.length === 0) return [];
    var copy = list.slice();
    copy.sort(function (a, b) {
      var nameA = String(a && a.name ? a.name : "");
      var nameB = String(b && b.name ? b.name : "");
      if (mode === "value") {
        var va = a && a.valueTotal !== null && a.valueTotal !== undefined ? a.valueTotal : -1;
        var vb = b && b.valueTotal !== null && b.valueTotal !== undefined ? b.valueTotal : -1;
        if (vb !== va) return vb - va;
        var qa = a && a.qty ? a.qty : 0;
        var qb = b && b.qty ? b.qty : 0;
        if (qb !== qa) return qb - qa;
        return nameA.localeCompare(nameB);
      }
      if (mode === "qty") {
        var q1 = a && a.qty ? a.qty : 0;
        var q2 = b && b.qty ? b.qty : 0;
        if (q2 !== q1) return q2 - q1;
        return nameA.localeCompare(nameB);
      }
      if (mode === "name") {
        return nameA.localeCompare(nameB);
      }
      // recent
      var ta = a && typeof a.lastT === "number" ? a.lastT : -1;
      var tb = b && typeof b.lastT === "number" ? b.lastT : -1;
      if (tb !== ta) return tb - ta;
      return nameA.localeCompare(nameB);
    });
    return copy;
  }

  var MOBS_WIDTH = 244;

  function size(rawSettings) {
    var s = normalizeSettings(rawSettings);

    if (s.overlayStyle === "bar") {
      var items = s.topBarItems;
      var w = 28; // frame borders + inner padding
      var count = 0;
      for (var i = 0; i < items.length; i++) {
        var key = items[i];
        if (TOP_BAR_WIDTHS[key]) {
          w += TOP_BAR_WIDTHS[key];
          count++;
        }
      }
      if (count > 1) {
        w += (count - 1) * 15; // separators
      }
      w += 28; // pop-out close button space
      return { width: Math.max(220, w), height: 46 };
    }

    // Panel mode
    var barSet = makeFieldSet(s.barFields);
    var barCount = 0;
    for (var b = 0; b < BAR_FIELD_ORDER.length; b++) {
      if (barSet[BAR_FIELD_ORDER[b]]) barCount++;
    }

    var baseH = 6 + 28 + 40 + (barCount * 17);
    if (s.overlayCollapsed) {
      return { width: 344, height: baseH };
    }

    var mainSet = makeFieldSet(s.mainFields);
    var h = baseH + 8 + 10; // body wrap + parchment padding/border

    // EXPERIENCE
    var expKeys = ["exp_gained", "kills", "exp_per_hour", "level_pct_per_hour", "time_to_level"];
    var expCount = 0;
    for (var e = 0; e < expKeys.length; e++) {
      if (mainSet[expKeys[e]]) expCount++;
    }
    if (expCount > 0) {
      h += 20 + expCount * 17;
    }
    if (mainSet.kills_by_mob) h += (expCount > 0 ? 0 : 20) + 5 * 15;

    // LOOT
    var lootRowKeys = ["mesos_picked_up", "mesos_per_hour", "items_picked_up", "item_value_npc"];
    var lootRows = 0;
    for (var l = 0; l < lootRowKeys.length; l++) {
      if (mainSet[lootRowKeys[l]]) lootRows++;
    }
    var hasItemList = Boolean(mainSet.item_list);
    if (lootRows > 0 || hasItemList) {
      h += 20 + lootRows * 17;
      if (hasItemList) {
        h += 22 + (s.listRows * 15 + 2) + 15;
      }
    }

    // SUPPLIES
    if (mainSet.supplies_detail || mainSet.potion_cost_per_hour) {
      h += 20 + 18;
    }

    // TOTALS
    var hasGross = Boolean(mainSet.gross_per_hour);
    var hasNet = Boolean(mainSet.net_per_hour);
    if (hasGross && hasNet) {
      h += 5 + 62;
    } else if (hasGross || hasNet) {
      h += 5 + 40;
    }

    // Diagnostics + Button Row
    h += 16 + 32;

    return { width: 344 + (s.overlayMonsters ? MOBS_WIDTH : 0), height: h };
  }

  // A mouse wheel notch is 100px, more than the whole item list is tall. Move a short way per notch, smoothly; nothing snaps to rows.
  function gentleWheel(view) {
    var goal = 0, until = 0;
    view.addEventListener("wheel", function (e) {
      if (e.ctrlKey || e.shiftKey || e.deltaMode !== 0 || Math.abs(e.deltaY) < 50) return;          // touchpads are already smooth
      var end = view.scrollHeight - view.clientHeight, now = Date.now(), from = now < until ? goal : view.scrollTop;
      var to = Math.max(0, Math.min(end, from + (e.deltaY > 0 ? 40 : -40)));
      if (Math.abs(to - from) < 1) return;          // already at the end: the wheel goes on to scroll the window
      e.preventDefault();
      goal = to; until = now + 250;
      view.scrollTo({ top: to, behavior: "smooth" });
    }, { passive: false });
  }

  // hold the mouse button and pull the list, as on a phone. Touch screens already do this themselves.
  function dragScroll(view) {
    var doc = view.ownerDocument, from = null;
    function room() { return view.scrollHeight > view.clientHeight; }
    function move(e) {
      if (!(e.buttons & 1)) return stop();          // the button was let go outside the window
      view.scrollTop = from.top - (e.clientY - from.y) / from.zoom;
      e.preventDefault();
    }
    function stop() {
      from = null;
      view.style.cursor = room() ? "grab" : "";
      doc.removeEventListener("mousemove", move);
      doc.removeEventListener("mouseup", stop);
    }
    view.addEventListener("mouseenter", function () { if (!from) view.style.cursor = room() ? "grab" : ""; });
    view.addEventListener("mousedown", function (e) {
      if (e.button !== 0 || !room()) return;
      e.preventDefault();          // no text selection while pulling
      var box = view.getBoundingClientRect();
      from = { y: e.clientY, top: view.scrollTop, zoom: view.offsetHeight ? box.height / view.offsetHeight || 1 : 1 };
      view.style.cursor = "grabbing";
      doc.addEventListener("mousemove", move);
      doc.addEventListener("mouseup", stop);
    });
  }

  function mount(containerElement, actions, opts) {
    if (!containerElement) {
      throw new Error("MesoOverlay.mount requires a containerElement");
    }
    var doc = containerElement.ownerDocument || global.document;
    var win = doc.defaultView || global;
    var isPopout = win !== global;
    var act = actions || {};
    var onOpenSettings = opts && typeof opts.onOpenSettings === "function" ? opts.onOpenSettings : null;

    ensureStyles(doc);

    var currentSettings = normalizeSettings(null);
    var currentView = normalizeView(null);
    var destroyed = false;

    // Two-step Reset confirm shared state
    var resetArmed = false;
    var resetTimer = null;
    var resetButtons = [];

    function syncResetButtons() {
      for (var i = 0; i < resetButtons.length; i++) {
        var btn = resetButtons[i];
        setText(btn, resetArmed ? "Sure?" : "Reset");
        if (resetArmed) {
          btn.classList.add("mo-btn-armed");
        } else {
          btn.classList.remove("mo-btn-armed");
        }
      }
    }

    function disarmReset() {
      resetArmed = false;
      if (resetTimer !== null) {
        win.clearTimeout(resetTimer);
        resetTimer = null;
      }
      syncResetButtons();
    }

    function handleResetClick() {
      if (!resetArmed) {
        resetArmed = true;
        syncResetButtons();
        resetTimer = win.setTimeout(function () {
          resetTimer = null;
          resetArmed = false;
          syncResetButtons();
        }, 3000);
      } else {
        disarmReset();
        if (typeof act.reset === "function") act.reset();
      }
    }

    function handleToggleClick() {
      if (typeof act.toggle === "function") act.toggle();
    }

    function handleSaveClick() {
      if (typeof act.saveRun === "function") act.saveRun();
    }

    function handleSettingsClick() {
      if (onOpenSettings) onOpenSettings();
    }

    function handleCollapseClick() {
      if (typeof act.setSetting === "function") {
        act.setSetting("overlayCollapsed", !currentSettings.overlayCollapsed);
      }
    }

    function handleSortClick() {
      var idx = SORT_ORDER.indexOf(currentSettings.itemSort);
      var next = SORT_ORDER[(idx + 1) % SORT_ORDER.length];
      if (typeof act.setSetting === "function") {
        act.setSetting("itemSort", next);
      }
    }

    function handleCloseClick() {
      if (isPopout && win && typeof win.close === "function") {
        win.close();
      }
    }

    // Root container
    var root = createEl(doc, "div", "mo-root mo-theme-day");
    containerElement.appendChild(root);

    // =========================================================================
    // PANEL UI
    // =========================================================================
    var panel = createEl(doc, "div", "mo-panel");
    root.appendChild(panel);

    // 1. Title Bar
    var titlebar = createEl(doc, "div", "mo-titlebar");
    titlebar.appendChild(createEl(doc, "span", "mo-coin", "M"));
    titlebar.appendChild(wordmark(doc, "mo-title"));

    var titleBtns = createEl(doc, "div", "mo-title-btns");
    var recBtn = createEl(doc, "button", "mo-btn mo-btn-sm mo-btn-green mo-btn-rec", "REC");
    recBtn.type = "button";
    recBtn.title = "Pause or resume";
    recBtn.addEventListener("click", handleToggleClick);
    titleBtns.appendChild(recBtn);

    var mobsBtn = createEl(doc, "button", "mo-btn mo-btn-sm mo-btn-blue", "MOBS");
    mobsBtn.type = "button";
    mobsBtn.title = "Show or hide what drops on this map";
    mobsBtn.style.padding = "0 5px";
    mobsBtn.addEventListener("click", function () {
      if (typeof act.setSetting === "function") act.setSetting("overlayMonsters", !currentSettings.overlayMonsters);
    });
    titleBtns.appendChild(mobsBtn);

    var collapseBtn = createEl(doc, "button", "mo-btn mo-btn-sm mo-btn-blue mo-btn-icon", "–");
    collapseBtn.type = "button";
    collapseBtn.title = "Collapse or expand";
    collapseBtn.addEventListener("click", handleCollapseClick);
    titleBtns.appendChild(collapseBtn);

    var closeBtn = createEl(doc, "button", "mo-btn mo-btn-sm mo-btn-red mo-btn-icon", "×");
    closeBtn.type = "button";
    closeBtn.title = "Close window";
    closeBtn.addEventListener("click", handleCloseClick);
    if (!isPopout) setHidden(closeBtn, true);
    titleBtns.appendChild(closeBtn);

    titlebar.appendChild(titleBtns);
    panel.appendChild(titlebar);

    // 2. Map Strip
    var mapStrip = createEl(doc, "div", "mo-mapstrip");
    var mapLeft = createEl(doc, "div", "mo-map-left");
    var mapSubEl = createEl(doc, "div", "mo-map-sub", "Hunting spot");
    var mapNameEl = createEl(doc, "div", "mo-map-name", "Unnamed spot");
    mapLeft.appendChild(mapSubEl);
    mapLeft.appendChild(mapNameEl);
    var clockEl = createEl(doc, "div", "mo-clock", "00:00:00");
    mapStrip.appendChild(mapLeft);
    mapStrip.appendChild(clockEl);
    panel.appendChild(mapStrip);

    // 3. Always-visible Bar Fields
    var barFieldsWrap = createEl(doc, "div", "mo-barfields");
    var barFieldNodes = {};
    for (var bf = 0; bf < BAR_FIELD_ORDER.length; bf++) {
      var bfKey = BAR_FIELD_ORDER[bf];
      var bfMeta = BAR_FIELD_META[bfKey];
      var bfRow = createEl(doc, "div", "mo-barfield-row mo-hidden");
      var bfLbl = createEl(doc, "span", "mo-barfield-lbl", bfMeta.label);
      var bfVal = createEl(doc, "span", "mo-barfield-val mo-c-" + (bfMeta.tone === "net" ? "green" : bfMeta.tone), "–");
      bfRow.appendChild(bfLbl);
      bfRow.appendChild(bfVal);
      barFieldsWrap.appendChild(bfRow);
      barFieldNodes[bfKey] = { row: bfRow, val: bfVal, tone: bfMeta.tone };
    }
    panel.appendChild(barFieldsWrap);

    // 4. Parchment Body
    var bodyWrap = createEl(doc, "div", "mo-body-wrap");
    var parch = createEl(doc, "div", "mo-parch");
    bodyWrap.appendChild(parch);
    panel.appendChild(bodyWrap);

    function createSectionHeader(label) {
      var hdr = createEl(doc, "div", "mo-sec-hdr");
      hdr.appendChild(createEl(doc, "div", "mo-sec-line"));
      hdr.appendChild(createEl(doc, "span", "mo-sec-lbl", label));
      return hdr;
    }

    function createMetricRow(label, valClass, withSub) {
      var row = createEl(doc, "div", "mo-row");
      var lbl = createEl(doc, "span", "mo-row-lbl", label);
      var right = createEl(doc, "div", "mo-row-right");
      var val = createEl(doc, "span", "mo-val " + (valClass || ""), "–");
      right.appendChild(val);
      var sub = null;
      if (withSub) {
        sub = createEl(doc, "span", "mo-val-sub", "");
        right.appendChild(sub);
      }
      row.appendChild(lbl);
      row.appendChild(right);
      return { row: row, val: val, sub: sub };
    }

    // EXPERIENCE section
    var expSec = createEl(doc, "div", "mo-sec");
    expSec.appendChild(createSectionHeader("EXPERIENCE"));
    var rExpGained = createMetricRow("EXP gained", "mo-c-ink", false);
    var rKills = createMetricRow("Kills", "mo-c-ink", false);
    var rExpHr = createMetricRow("EXP / hour", "mo-val-big mo-c-blue", false);
    var rLvlPctHr = createMetricRow("Level % / hour", "mo-c-ink", true);
    var rTtl = createMetricRow("Time to level", "mo-c-ink", false);
    expSec.appendChild(rExpGained.row);
    expSec.appendChild(rKills.row);
    // kills by monster: always five lines while switched on, so the overlay does not change height as they fill in
    var mobRows = [];
    var mobBox = createEl(doc, "div", "mo-mobkills");
    for (var mk = 0; mk < 5; mk++) {
      var mr = createMetricRow("", "mo-c-muted", false);
      mr.row.classList.add("mo-mobkill-row");
      mobRows.push(mr);
      mobBox.appendChild(mr.row);
    }
    expSec.appendChild(mobBox);
    expSec.appendChild(rExpHr.row);
    expSec.appendChild(rLvlPctHr.row);
    expSec.appendChild(rTtl.row);
    parch.appendChild(expSec);

    // LOOT section
    var lootSec = createEl(doc, "div", "mo-sec");
    lootSec.appendChild(createSectionHeader("LOOT"));
    var rMesos = createMetricRow("Mesos picked up", "mo-c-ink", false);
    var rMesosHr = createMetricRow("Mesos / hour", "mo-val-big mo-c-gold", false);
    var rItems = createMetricRow("Items picked up", "mo-c-ink", true);
    var rItemVal = createMetricRow("Item value", "mo-c-ink", true);
    lootSec.appendChild(rMesos.row);
    lootSec.appendChild(rMesosHr.row);
    lootSec.appendChild(rItems.row);
    lootSec.appendChild(rItemVal.row);

    // Item List inside LOOT
    var itemBlock = createEl(doc, "div", "mo-items-block");
    var itemHdr = createEl(doc, "div", "mo-items-hdr");
    var itemTitleEl = createEl(doc, "span", "mo-items-title", "Every item picked up (0 types)");
    var itemSortBtn = createEl(doc, "button", "mo-btn mo-btn-gray mo-sort-btn", "sort: newest");
    itemSortBtn.type = "button";
    itemSortBtn.addEventListener("click", handleSortClick);
    itemHdr.appendChild(itemTitleEl);
    itemHdr.appendChild(itemSortBtn);
    itemBlock.appendChild(itemHdr);

    var itemBox = createEl(doc, "div", "mo-items-box");
    var itemView = createEl(doc, "div", "mo-items-view");
    var itemListEl = createEl(doc, "div", "mo-items-list");
    var itemEmptyEl = createEl(doc, "div", "mo-items-empty", "nothing picked up yet");
    itemView.appendChild(itemListEl);
    itemView.appendChild(itemEmptyEl);
    itemBox.appendChild(itemView);

    // Custom 11px scrollbar
    var sbEl = createEl(doc, "div", "mo-sb mo-hidden");
    var sbUp = createEl(doc, "button", "mo-sb-btn");
    sbUp.type = "button";
    sbUp.appendChild(createArrowIcon(doc, "up"));
    var sbTrack = createEl(doc, "div", "mo-sb-track");
    var sbThumb = createEl(doc, "div", "mo-sb-thumb");
    sbTrack.appendChild(sbThumb);
    var sbDown = createEl(doc, "button", "mo-sb-btn");
    sbDown.type = "button";
    sbDown.appendChild(createArrowIcon(doc, "down"));
    sbEl.appendChild(sbUp);
    sbEl.appendChild(sbTrack);
    sbEl.appendChild(sbDown);
    itemBox.appendChild(sbEl);
    itemBlock.appendChild(itemBox);

    var itemFoot = createEl(doc, "div", "mo-items-foot");
    var itemRangeEl = createEl(doc, "span", "mo-items-range", "");
    itemFoot.appendChild(itemRangeEl);
    itemBlock.appendChild(itemFoot);
    lootSec.appendChild(itemBlock);
    parch.appendChild(lootSec);

    // Item list scroll state & custom scrollbar interaction
    var itemRowPool = [];
    var renderedItemCount = 0;
    var renderedVisibleRows = 6;
    var draggingThumb = false;
    var dragStartY = 0;
    var dragStartScroll = 0;

    function syncScrollbar() {
      var total = renderedItemCount;
      var vis = renderedVisibleRows;
      if (total === 0) {
        setHidden(sbEl, true);
        setText(itemRangeEl, "");
        return;
      }
      var maxScroll = Math.max(0, (total - vis) * 15);
      if (itemView.scrollTop > maxScroll) {
        itemView.scrollTop = maxScroll;
      }
      var needSb = total > vis;
      setHidden(sbEl, !needSb);

      var firstIdx = Math.floor((itemView.scrollTop + 7) / 15) + 1;
      if (firstIdx < 1) firstIdx = 1;
      if (firstIdx > total) firstIdx = total;
      var lastIdx = Math.min(total, firstIdx + vis - 1);
      setText(itemRangeEl, firstIdx + "-" + lastIdx + " of " + total);

      if (needSb) {
        var trackH = sbTrack.clientHeight || Math.max(12, vis * 15 - 22);
        var thumbH = Math.max(14, Math.round((vis / total) * trackH));
        var maxTop = Math.max(0, trackH - thumbH);
        var ratio = maxScroll > 0 ? itemView.scrollTop / maxScroll : 0;
        sbThumb.style.height = thumbH + "px";
        sbThumb.style.top = Math.round(ratio * maxTop) + "px";
      }
    }

    itemView.addEventListener("scroll", syncScrollbar);
    gentleWheel(itemView);
    dragScroll(itemView);
    sbUp.addEventListener("click", function () {
      itemView.scrollTop = Math.max(0, itemView.scrollTop - 15);
      syncScrollbar();
    });
    sbDown.addEventListener("click", function () {
      itemView.scrollTop = itemView.scrollTop + 15;
      syncScrollbar();
    });
    sbTrack.addEventListener("mousedown", function (e) {
      if (e.target === sbThumb) return;
      var rect = sbTrack.getBoundingClientRect();
      var clickY = e.clientY - rect.top;
      var ratio = rect.height > 0 ? Math.max(0, Math.min(1, clickY / rect.height)) : 0;
      var maxScroll = Math.max(0, (renderedItemCount - renderedVisibleRows) * 15);
      itemView.scrollTop = Math.round(ratio * maxScroll);
      syncScrollbar();
    });

    function onThumbMouseMove(e) {
      if (!draggingThumb) return;
      var trackH = sbTrack.clientHeight || 1;
      var thumbH = sbThumb.offsetHeight || 14;
      var maxTop = Math.max(1, trackH - thumbH);
      var maxScroll = Math.max(0, (renderedItemCount - renderedVisibleRows) * 15);
      var dy = e.clientY - dragStartY;
      itemView.scrollTop = Math.max(0, Math.min(maxScroll, dragStartScroll + (dy / maxTop) * maxScroll));
      syncScrollbar();
    }

    function onThumbMouseUp() {
      if (!draggingThumb) return;
      draggingThumb = false;
      doc.removeEventListener("mousemove", onThumbMouseMove);
      doc.removeEventListener("mouseup", onThumbMouseUp);
    }

    sbThumb.addEventListener("mousedown", function (e) {
      e.preventDefault();
      e.stopPropagation();
      draggingThumb = true;
      dragStartY = e.clientY;
      dragStartScroll = itemView.scrollTop;
      doc.addEventListener("mousemove", onThumbMouseMove);
      doc.addEventListener("mouseup", onThumbMouseUp);
    });

    // SUPPLIES USED section
    var supSec = createEl(doc, "div", "mo-sec");
    supSec.appendChild(createSectionHeader("SUPPLIES USED"));
    var supNullEl = createEl(doc, "div", "mo-sup-null", "Looking for your quickslots...");
    var supSlotsWrap = createEl(doc, "div", "mo-sup-slots");
    var rPotCostHr = createMetricRow("Potion cost / hour", "mo-c-red", false);
    supSec.appendChild(supNullEl);
    supSec.appendChild(supSlotsWrap);
    supSec.appendChild(rPotCostHr.row);
    parch.appendChild(supSec);
    var slotRowPool = [];

    // TOTALS card
    var totalsCard = createEl(doc, "div", "mo-totals mo-totals-both");
    var grossWrap = createEl(doc, "div", "mo-tot-block");
    var grossTop = createEl(doc, "div", "mo-tot-row");
    grossTop.appendChild(createEl(doc, "span", "mo-tot-lbl", "Theoretical gross / hr"));
    var grossValEl = createEl(doc, "span", "mo-val mo-val-big mo-c-gold", "–");
    grossTop.appendChild(grossValEl);
    grossWrap.appendChild(grossTop);
    grossWrap.appendChild(createEl(doc, "div", "mo-tot-sub", "(mesos + value of all items picked up)"));
    totalsCard.appendChild(grossWrap);

    var totalsDiv = createEl(doc, "div", "mo-tot-div");
    totalsCard.appendChild(totalsDiv);

    var netWrap = createEl(doc, "div", "mo-tot-row");
    netWrap.appendChild(createEl(doc, "span", "mo-tot-lbl", "Net after potions / hr"));
    var netValEl = createEl(doc, "span", "mo-val mo-val-net mo-c-green", "–");
    netWrap.appendChild(netValEl);
    totalsCard.appendChild(netWrap);
    parch.appendChild(totalsCard);

    // 5. Diagnostics Strip
    var diagStrip = createEl(doc, "div", "mo-diag");
    var diagTxtEl = createEl(doc, "span", "mo-diag-txt", "EXP –");
    diagStrip.appendChild(diagTxtEl);
    panel.appendChild(diagStrip);

    // 6. Button Row
    var btnRow = createEl(doc, "div", "mo-btnrow");
    var pauseBtn = createEl(doc, "button", "mo-btn mo-btn-blue mo-btn-main mo-btn-pause", "Pause");
    pauseBtn.type = "button";
    pauseBtn.addEventListener("click", handleToggleClick);
    btnRow.appendChild(pauseBtn);

    var panelResetBtn = createEl(doc, "button", "mo-btn mo-btn-red mo-btn-main mo-btn-reset", "Reset");
    panelResetBtn.type = "button";
    panelResetBtn.addEventListener("click", handleResetClick);
    resetButtons.push(panelResetBtn);
    btnRow.appendChild(panelResetBtn);

    var saveBtn = createEl(doc, "button", "mo-btn mo-btn-orange mo-btn-main mo-btn-save", "Save Run");
    saveBtn.type = "button";
    saveBtn.addEventListener("click", handleSaveClick);
    btnRow.appendChild(saveBtn);

    var gearBtn = createEl(doc, "button", "mo-btn mo-btn-gray mo-btn-gear");
    gearBtn.type = "button";
    gearBtn.title = "Settings";
    gearBtn.appendChild(createGearIcon(doc));
    gearBtn.addEventListener("click", handleSettingsClick);
    btnRow.appendChild(gearBtn);

    // 7. Resize Grip
    btnRow.appendChild(createGripIcon(doc));
    panel.appendChild(btnRow);

    // =========================================================================
    // WIDE BAR UI
    // =========================================================================
    var barWrap = createEl(doc, "div", "mo-bar mo-hidden");
    var barInner = createEl(doc, "div", "mo-bar-inner");
    barWrap.appendChild(barInner);
    root.appendChild(barWrap);

    var lastBarSig = "";
    var barNodes = [];
    var barResetBtn = null;

    function rebuildBar(itemKeys) {
      if (barResetBtn) {
        var rIdx = resetButtons.indexOf(barResetBtn);
        if (rIdx !== -1) resetButtons.splice(rIdx, 1);
        barResetBtn = null;
      }
      while (barInner.firstChild) {
        barInner.removeChild(barInner.firstChild);
      }
      barNodes = [];

      var added = 0;
      for (var i = 0; i < itemKeys.length; i++) {
        var key = itemKeys[i];
        var built = buildBarItem(key);
        if (!built) continue;
        if (added > 0) {
          barInner.appendChild(createEl(doc, "div", "mo-bar-sep"));
        }
        barInner.appendChild(built.el);
        barNodes.push(built);
        added++;
      }

      if (isPopout) {
        var barClose = createEl(doc, "button", "mo-btn mo-btn-red mo-bar-close", "×");
        barClose.type = "button";
        barClose.title = "Close window";
        barClose.addEventListener("click", handleCloseClick);
        barInner.appendChild(barClose);
      }
      syncResetButtons();
    }

    function makeSimpleBarCol(key, labelText, valToneClass, bigVal) {
      var wrap = createEl(doc, "div", "mo-bar-item mo-bar-col");
      wrap.appendChild(createEl(doc, "span", "mo-bar-lbl", labelText));
      var valEl = createEl(doc, "span", "mo-bar-val " + (bigVal ? "mo-bar-val-big " : "") + valToneClass, "–");
      wrap.appendChild(valEl);
      return { key: key, el: wrap, valEl: valEl };
    }

    function buildBarItem(key) {
      if (key === "brand") {
        var bWrap = createEl(doc, "div", "mo-bar-item mo-bar-brand");
        bWrap.appendChild(createEl(doc, "span", "mo-coin", "M"));
        bWrap.appendChild(wordmark(doc, "mo-bar-brand-txt"));
        return { key: key, el: bWrap };
      }
      if (key === "status") {
        var sWrap = createEl(doc, "div", "mo-bar-item mo-bar-col");
        var sTop = createEl(doc, "div", "mo-bar-status-top");
        var dot = createEl(doc, "span", "mo-bar-dot mo-bar-dot-rec");
        var clk = createEl(doc, "span", "mo-bar-val mo-b-white", "00:00:00");
        sTop.appendChild(dot);
        sTop.appendChild(clk);
        var spot = createEl(doc, "span", "mo-bar-sub", "Unnamed spot");
        sWrap.appendChild(sTop);
        sWrap.appendChild(spot);
        return { key: key, el: sWrap, dotEl: dot, clkEl: clk, spotEl: spot };
      }
      if (key === "exp_block") {
        return makeSimpleBarCol(key, "EXP / HR", "mo-b-blue", true);
      }
      if (key === "loot_block") {
        var lWrap = createEl(doc, "div", "mo-bar-item mo-bar-col");
        lWrap.appendChild(createEl(doc, "span", "mo-bar-lbl", "LOOT"));
        var lVals = createEl(doc, "div", "mo-bar-loot-vals");
        var mEl = createEl(doc, "span", "mo-bar-val mo-b-gold", "–");
        var iEl = createEl(doc, "span", "mo-bar-sub", "0 items");
        lVals.appendChild(mEl);
        lVals.appendChild(iEl);
        lWrap.appendChild(lVals);
        return { key: key, el: lWrap, mesosEl: mEl, itemsEl: iEl };
      }
      if (key === "potion_hr") return makeSimpleBarCol(key, "POTIONS / HR", "mo-b-red", false);
      if (key === "net_hr") return makeSimpleBarCol(key, "NET / HR", "mo-b-green", false);
      if (key === "gross_hr") return makeSimpleBarCol(key, "GROSS / HR", "mo-b-gold", false);
      if (key === "exp_hr") return makeSimpleBarCol(key, "EXP / HR", "mo-b-blue", false);
      if (key === "mesos_hr") return makeSimpleBarCol(key, "MESOS / HR", "mo-b-gold", false);
      if (key === "items_hr") return makeSimpleBarCol(key, "ITEMS / HR", "mo-b-white", false);
      if (key === "kills_hr") return makeSimpleBarCol(key, "KILLS / HR", "mo-b-white", false);
      if (key === "exp_gained") return makeSimpleBarCol(key, "EXP", "mo-b-white", false);
      if (key === "kills") return makeSimpleBarCol(key, "KILLS", "mo-b-white", false);
      if (key === "mesos_total") return makeSimpleBarCol(key, "MESOS", "mo-b-gold", false);
      if (key === "items_total") return makeSimpleBarCol(key, "ITEMS", "mo-b-white", false);
      if (key === "level_pct_hr") return makeSimpleBarCol(key, "LVL % / HR", "mo-b-blue", false);
      if (key === "time_to_level") return makeSimpleBarCol(key, "TO LEVEL", "mo-b-amber", false);
      if (key === "timer") return makeSimpleBarCol(key, "TIME", "mo-b-white", false);
      if (key === "map") {
        var mWrap = createEl(doc, "div", "mo-bar-item mo-bar-col");
        mWrap.appendChild(createEl(doc, "span", "mo-bar-lbl", "SPOT"));
        var mapEl = createEl(doc, "span", "mo-bar-sub mo-b-white", "Unnamed spot");
        mWrap.appendChild(mapEl);
        return { key: key, el: mWrap, valEl: mapEl };
      }
      if (key === "btn_pause") {
        var bpWrap = createEl(doc, "div", "mo-bar-item");
        var bpBtn = createEl(doc, "button", "mo-btn mo-btn-blue mo-bar-btn", "Pause");
        bpBtn.type = "button";
        bpBtn.addEventListener("click", handleToggleClick);
        bpWrap.appendChild(bpBtn);
        return { key: key, el: bpWrap, btnEl: bpBtn };
      }
      if (key === "btn_reset") {
        var brWrap = createEl(doc, "div", "mo-bar-item");
        var brBtn = createEl(doc, "button", "mo-btn mo-btn-red mo-bar-btn", "Reset");
        brBtn.type = "button";
        brBtn.addEventListener("click", handleResetClick);
        barResetBtn = brBtn;
        resetButtons.push(brBtn);
        brWrap.appendChild(brBtn);
        return { key: key, el: brWrap, btnEl: brBtn };
      }
      if (key === "btn_settings") {
        var bsWrap = createEl(doc, "div", "mo-bar-item");
        var bsBtn = createEl(doc, "button", "mo-btn mo-btn-gray mo-bar-gear");
        bsBtn.type = "button";
        bsBtn.title = "Settings";
        bsBtn.appendChild(createGearIcon(doc));
        bsBtn.addEventListener("click", handleSettingsClick);
        bsWrap.appendChild(bsBtn);
        return { key: key, el: bsWrap };
      }
      return null;
    }

    function updateBarValues(v) {
      var clkText = fmtClock(v.durationS);
      var spotText = v.runLabel || "Unnamed spot";
      var isRunning = v.running;

      for (var i = 0; i < barNodes.length; i++) {
        var node = barNodes[i];
        var k = node.key;
        if (k === "status") {
          node.dotEl.className = "mo-bar-dot " + (isRunning ? "mo-bar-dot-rec" : "mo-bar-dot-paused");
          node.clkEl.className = "mo-bar-val " + (isRunning ? "mo-b-white" : "mo-b-amber");
          setText(node.clkEl, clkText);
          setText(node.spotEl, spotText);
        } else if (k === "exp_block" || k === "exp_hr") {
          setText(node.valEl, fmtRate(v.exp.perHour));
        } else if (k === "loot_block") {
          setText(node.mesosEl, fmtRate(v.mesos.perHour));
          var cnt = v.items.pickedUp;
          setText(node.itemsEl, cnt !== null && cnt !== undefined ? fmtInt(cnt) + " items" : "–");
        } else if (k === "potion_hr") {
          setText(node.valEl, v.potions ? fmtRate(v.potions.costPerHour) : "–");
        } else if (k === "net_hr") {
          var net = v.theoretical.netPerHour;
          var netNeg = net !== null && net !== undefined && net < 0;
          node.valEl.className = "mo-bar-val " + (netNeg ? "mo-b-red" : "mo-b-green");
          setText(node.valEl, fmtRate(net));
        } else if (k === "gross_hr") {
          setText(node.valEl, fmtRate(v.theoretical.grossPerHour));
        } else if (k === "mesos_hr") {
          setText(node.valEl, fmtRate(v.mesos.perHour));
        } else if (k === "items_hr") {
          setText(node.valEl, fmtRate(v.items.perHour));
        } else if (k === "kills_hr") {
          setText(node.valEl, fmtRate(v.exp.killsPerHour));
        } else if (k === "exp_gained") {
          setText(node.valEl, fmtInt(v.exp.total));
        } else if (k === "kills") {
          setText(node.valEl, fmtInt(v.exp.kills));
        } else if (k === "mesos_total") {
          setText(node.valEl, fmtInt(v.mesos.total));
        } else if (k === "items_total") {
          setText(node.valEl, fmtInt(v.items.pickedUp));
        } else if (k === "level_pct_hr") {
          setText(node.valEl, fmtPct(v.exp.pctPerHour));
        } else if (k === "time_to_level") {
          setText(node.valEl, fmtTTL(v.exp.timeToLevelH));
        } else if (k === "timer") {
          node.valEl.className = "mo-bar-val " + (isRunning ? "mo-b-white" : "mo-b-amber");
          setText(node.valEl, clkText);
        } else if (k === "map") {
          setText(node.valEl, spotText);
        } else if (k === "btn_pause") {
          setText(node.btnEl, isRunning ? "Pause" : "Resume");
          node.btnEl.classList.toggle("mo-beat", !isRunning && Boolean(currentSettings.animations));
        }
      }
    }

    function updatePanel(v, s) {
      var isRunning = v.running;

      // Title bar status pill & collapse button
      if (isRunning) {
        recBtn.className = "mo-btn mo-btn-sm mo-btn-green mo-btn-rec";
        setText(recBtn, "REC");
      } else {
        recBtn.className = "mo-btn mo-btn-sm mo-btn-orange mo-btn-paused";
        setText(recBtn, "PAUSED");
      }
      setText(collapseBtn, s.overlayCollapsed ? "+" : "–");

      // Map strip
      var subMsg = "Hunting spot";
      if (v.autoPaused) {
        subMsg = "Auto-paused";
      } else if (v.status && v.status.phase && v.status.phase !== "tracking" && v.status.message) {
        subMsg = v.status.message;
      }
      setText(mapSubEl, subMsg);
      setText(mapNameEl, v.runLabel || "Unnamed spot");
      setText(clockEl, fmtClock(v.durationS));
      if (isRunning) {
        clockEl.classList.remove("mo-clock-paused");
      } else {
        clockEl.classList.add("mo-clock-paused");
      }

      // Bar fields (always visible)
      var barSet = makeFieldSet(s.barFields);
      var visibleBarFields = 0;
      for (var i = 0; i < BAR_FIELD_ORDER.length; i++) {
        var key = BAR_FIELD_ORDER[i];
        var node = barFieldNodes[key];
        var show = Boolean(barSet[key]);
        setHidden(node.row, !show);
        if (show) {
          visibleBarFields++;
          var res = getBarFieldValue(key, v);
          setText(node.val, res.text);
          if (node.tone === "net") {
            node.val.className = "mo-barfield-val " + (res.neg ? "mo-c-red" : "mo-c-green");
          }
        }
      }
      setHidden(barFieldsWrap, visibleBarFields === 0);

      // Collapsed toggle
      if (s.overlayCollapsed) {
        panel.classList.add("mo-collapsed");
        setHidden(bodyWrap, true);
        setHidden(diagStrip, true);
        setHidden(btnRow, true);
        return;
      }
      panel.classList.remove("mo-collapsed");
      setHidden(bodyWrap, false);
      setHidden(diagStrip, false);
      setHidden(btnRow, false);

      var mainSet = makeFieldSet(s.mainFields);

      // EXPERIENCE
      var showExpGained = Boolean(mainSet.exp_gained);
      var showKills = Boolean(mainSet.kills);
      var showExpHr = Boolean(mainSet.exp_per_hour);
      var showLvlPct = Boolean(mainSet.level_pct_per_hour);
      var showTtl = Boolean(mainSet.time_to_level);
      var showByMob = Boolean(mainSet.kills_by_mob);
      var showExpSec = showExpGained || showKills || showByMob || showExpHr || showLvlPct || showTtl;
      setHidden(expSec, !showExpSec);
      if (showExpSec) {
        setHidden(rExpGained.row, !showExpGained);
        setHidden(rKills.row, !showKills);
        setHidden(mobBox, !showByMob);
        if (showByMob) {
          var byMob = v.exp.byMob || [], top = byMob.slice(0, 4), known = 0;
          for (var t = 0; t < top.length; t++) known += top[t][1];
          var rest = Math.max(0, (v.exp.kills || 0) - known);
          for (var r = 0; r < 5; r++) {
            var line = r < top.length ? top[r] : null;
            var other = r === top.length && rest > 0;
            setText(mobRows[r].row.firstChild, line ? line[0] : other ? (byMob.length > 4 ? "Others / not sure" : "Not sure which") : "\u00a0");
            setText(mobRows[r].val, line ? fmtInt(line[1]) : other ? fmtInt(rest) : "");
          }
        }
        setHidden(rExpHr.row, !showExpHr);
        setHidden(rLvlPctHr.row, !showLvlPct);
        setHidden(rTtl.row, !showTtl);

        if (showExpGained) setText(rExpGained.val, fmtInt(v.exp.total));
        if (showKills) setText(rKills.val, fmtInt(v.exp.kills));
        if (showExpHr) setText(rExpHr.val, fmtRate(v.exp.perHour));
        if (showLvlPct) {
          setText(rLvlPctHr.val, fmtPct(v.exp.pctPerHour));
          var pg = v.exp.pctGained;
          setText(rLvlPctHr.sub, pg !== null && pg !== undefined && isFinite(pg) ? "+" + pg.toFixed(2) + "%" : "");
        }
        if (showTtl) setText(rTtl.val, fmtTTL(v.exp.timeToLevelH));
      }

      // LOOT
      var showMesos = Boolean(mainSet.mesos_picked_up);
      var showMesosHr = Boolean(mainSet.mesos_per_hour);
      var showItems = Boolean(mainSet.items_picked_up);
      var showItemVal = Boolean(mainSet.item_value_npc);
      var showItemList = Boolean(mainSet.item_list);
      var showLootSec = showMesos || showMesosHr || showItems || showItemVal || showItemList;
      setHidden(lootSec, !showLootSec);
      if (showLootSec) {
        setHidden(rMesos.row, !showMesos);
        setHidden(rMesosHr.row, !showMesosHr);
        setHidden(rItems.row, !showItems);
        setHidden(rItemVal.row, !showItemVal);
        setHidden(itemBlock, !showItemList);

        if (showMesos) setText(rMesos.val, fmtInt(v.mesos.total));
        if (showMesosHr) setText(rMesosHr.val, fmtRate(v.mesos.perHour));
        if (showItems) {
          setText(rItems.val, fmtInt(v.items.pickedUp));
          var iph = v.items.perHour;
          setText(rItems.sub, iph !== null && iph !== undefined && isFinite(iph) ? fmtRate(iph) + "/hr" : "");
        }
        if (showItemVal) {
          var rawList = Array.isArray(v.items.list) ? v.items.list : [];
          var hasUnknown = false;
          for (var u = 0; u < rawList.length; u++) {
            if (rawList[u] && rawList[u].unknown) {
              hasUnknown = true;
              break;
            }
          }
          var vt = v.items.valueTotal;
          setText(rItemVal.val, vt !== null && vt !== undefined && isFinite(vt) ? fmtInt(vt) + (hasUnknown ? "*" : "") : "–");
          var vph = v.items.valuePerHour;
          setText(rItemVal.sub, vph !== null && vph !== undefined && isFinite(vph) ? fmtRate(vph) + "/hr" : "");
        }
        if (showItemList) {
          var sorted = sortItems(v.items.list, s.itemSort);
          var nTypes = sorted.length;
          setText(itemTitleEl, "Every item picked up (" + nTypes + (nTypes === 1 ? " type)" : " types)"));
          setText(itemSortBtn, SORT_LABELS[s.itemSort] || "sort: newest");

          renderedVisibleRows = s.listRows;
          renderedItemCount = nTypes;
          var boxH = s.listRows * 15;
          if (itemBox.style.height !== (boxH + 2) + "px") {
            itemBox.style.height = (boxH + 2) + "px";
          }

          if (nTypes === 0) {
            setHidden(itemListEl, true);
            setHidden(itemEmptyEl, false);
          } else {
            setHidden(itemListEl, false);
            setHidden(itemEmptyEl, true);

            while (itemRowPool.length < nTypes) {
              var iRow = createEl(doc, "div", "mo-item-row");
              var iName = createEl(doc, "span", "mo-item-name");
              var iQty = createEl(doc, "span", "mo-item-qty");
              var iVal = createEl(doc, "span", "mo-item-val");
              iRow.appendChild(iName);
              iRow.appendChild(iQty);
              iRow.appendChild(iVal);
              itemListEl.appendChild(iRow);
              itemRowPool.push({ row: iRow, name: iName, qty: iQty, val: iVal });
            }
            while (itemRowPool.length > nTypes) {
              var rem = itemRowPool.pop();
              itemListEl.removeChild(rem.row);
            }

            for (var idx = 0; idx < nTypes; idx++) {
              var it = sorted[idx] || {};
              var rObj = itemRowPool[idx];
              var nm = typeof it.name === "string" ? it.name : "";
              setText(rObj.name, nm);
              rObj.name.title = nm;
              setText(rObj.qty, "×" + fmtInt(it.qty));
              if (it.unknown) {
                rObj.row.classList.add("mo-unknown");
                setText(rObj.val, "?");
              } else {
                rObj.row.classList.remove("mo-unknown");
                setText(rObj.val, fmtInt(it.valueTotal));
              }
            }
          }
          syncScrollbar();
        }
      }

      // SUPPLIES USED
      var showSupDetail = Boolean(mainSet.supplies_detail);
      var showPotCost = Boolean(mainSet.potion_cost_per_hour);
      var showSupSec = showSupDetail || showPotCost;
      setHidden(supSec, !showSupSec);
      if (showSupSec) {
        if (!v.potions) {
          setHidden(supNullEl, false);
          setHidden(supSlotsWrap, true);
          setHidden(rPotCostHr.row, true);
        } else {
          setHidden(supNullEl, true);
          setHidden(supSlotsWrap, !showSupDetail);
          setHidden(rPotCostHr.row, !showPotCost);

          if (showSupDetail) {
            var slots = Array.isArray(v.potions.slots) ? v.potions.slots : [];
            while (slotRowPool.length < slots.length) {
              var sRow = createEl(doc, "div", "mo-slot-row");
              var sName = createEl(doc, "span", "mo-slot-name");
              var sUsed = createEl(doc, "span", "mo-slot-used");
              var sCost = createEl(doc, "span", "mo-slot-cost");
              sRow.appendChild(sName);
              sRow.appendChild(sUsed);
              sRow.appendChild(sCost);
              supSlotsWrap.appendChild(sRow);
              slotRowPool.push({ row: sRow, name: sName, used: sUsed, cost: sCost });
            }
            while (slotRowPool.length > slots.length) {
              var sRem = slotRowPool.pop();
              supSlotsWrap.removeChild(sRem.row);
            }
            for (var si = 0; si < slots.length; si++) {
              var sl = slots[si] || {};
              var sObj = slotRowPool[si];
              setText(sObj.name, typeof sl.name === "string" ? sl.name : "");
              setText(sObj.used, "×" + fmtInt(sl.used));
              setText(sObj.cost, fmtInt(sl.cost));
            }
          }
          if (showPotCost) {
            setText(rPotCostHr.val, fmtRate(v.potions.costPerHour));
          }
        }
      }

      // TOTALS CARD
      var showGross = Boolean(mainSet.gross_per_hour);
      var showNet = Boolean(mainSet.net_per_hour);
      var showTotals = showGross || showNet;
      setHidden(totalsCard, !showTotals);
      if (showTotals) {
        setHidden(grossWrap, !showGross);
        setHidden(netWrap, !showNet);
        setHidden(totalsDiv, !(showGross && showNet));
        if (showGross && showNet) {
          totalsCard.classList.add("mo-totals-both");
          totalsCard.classList.remove("mo-totals-one");
        } else {
          totalsCard.classList.remove("mo-totals-both");
          totalsCard.classList.add("mo-totals-one");
        }
        if (showGross) {
          setText(grossValEl, fmtRate(v.theoretical.grossPerHour));
        }
        if (showNet) {
          var netV = v.theoretical.netPerHour;
          var isNeg = netV !== null && netV !== undefined && netV < 0;
          netValEl.className = "mo-val mo-val-net " + (isNeg ? "mo-c-red" : "mo-c-green");
          setText(netValEl, fmtRate(netV));
        }
      }

      // Hide parchment wrapper completely if all sections hidden
      setHidden(bodyWrap, !(showExpSec || showLootSec || showSupSec || showTotals));

      // Diagnostics strip
      var diagParts = [];
      if (v.game.expBar !== null && v.game.expBar !== undefined && isFinite(v.game.expBar)) {
        var expPart = "EXP " + fmtInt(v.game.expBar);
        if (v.game.expPct !== null && v.game.expPct !== undefined && isFinite(v.game.expPct)) {
          expPart += " (" + v.game.expPct.toFixed(2) + "%)";
        }
        diagParts.push(expPart);
      } else {
        diagParts.push("EXP –");
      }
      if (v.game.size) {
        diagParts.push(String(v.game.size));
      }
      if (v.game.msPerFrame !== null && v.game.msPerFrame !== undefined && isFinite(v.game.msPerFrame)) {
        diagParts.push(v.game.msPerFrame.toFixed(1) + "ms");
      }
      setText(diagTxtEl, diagParts.join(" · "));

      // Bottom buttons
      setText(pauseBtn, isRunning ? "Pause" : "Resume");
      pauseBtn.classList.toggle("mo-beat", !isRunning && s.animations);
    }

    // what lives on this map and what it drops. Rebuilt only when it changes, so the scroll position stays.
    var mobsBox = createEl(doc, "div", "mo-mobs");
    var mobsScroll = createEl(doc, "div", "mo-mobs-scroll");
    mobsBox.appendChild(mobsScroll);
    root.appendChild(mobsBox);
    setHidden(mobsBox, true);
    var mobsShown = null;
    var noticeEl = createEl(doc, "div", "mo-notice");      // the green message: a row count was detected
    root.appendChild(noticeEl);
    setHidden(noticeEl, true);
    gentleWheel(mobsScroll);
    dragScroll(mobsScroll);
    var withMobs = Boolean(opts && opts.monsters);          // the pop-out only: the page has its own monsters panel

    function fmtShort(n) {
      if (typeof n !== "number") return "–";
      if (n >= 1000000) return (n / 1000000).toFixed(1) + "M";
      if (n >= 10000) return Math.round(n / 1000) + "k";
      return addCommas(Math.round(n));
    }
    function fmtDrop(rate) {
      if (typeof rate !== "number") return "–";
      return (rate >= 10 ? rate.toFixed(0) : rate >= 1 ? rate.toFixed(1) : rate.toFixed(2)) + "%";
    }

    function updateMobs(v, s) {
      var show = withMobs && s.overlayMonsters && s.overlayStyle !== "bar" && !s.overlayCollapsed;
      setHidden(mobsBtn, !withMobs);
      setHidden(mobsBox, !show);
      root.classList.toggle("mo-with-mobs", show);
      if (!show) return;
      var m = v.monsters;
      var signature = JSON.stringify([m, v.map.name || ""]);
      if (signature === mobsShown) return;
      mobsShown = signature;
      mobsScroll.textContent = "";
      mobsScroll.appendChild(createEl(doc, "div", "mo-mobs-title", "Monsters here"));
      var mobs = (m && m.mobs) || [];
      if (!mobs.length) {
        var why = !v.map.name ? "Waiting for the map name from your minimap." : "No monsters listed for this map.";
        mobsScroll.appendChild(createEl(doc, "div", "mo-mobs-none", why));
        return;
      }
      for (var i = 0; i < mobs.length; i++) {
        var mob = mobs[i];
        mobsScroll.appendChild(createEl(doc, "div", "mo-mob", mob.name + (mob.level ? "  ·  Lv " + mob.level : "")));
        for (var j = 0; j < mob.drops.length; j++) {
          var d = mob.drops[j];
          var row = createEl(doc, "div", "mo-drop" + (d.high ? " mo-high" : "") + (d.picked ? " mo-picked" : ""));
          var name = createEl(doc, "span", "mo-drop-name", d.item);
          name.title = d.item;
          row.appendChild(name);
          row.appendChild(createEl(doc, "span", "mo-drop-rate", fmtDrop(d.rate)));
          row.appendChild(createEl(doc, "span", "mo-drop-val", fmtShort(d.value)));
          mobsScroll.appendChild(row);
        }
      }
    }

    function update(view, settings) {
      if (destroyed) return;
      currentView = normalizeView(view);
      currentSettings = normalizeSettings(settings);

      // Theme class
      var themeCls = "mo-root mo-theme-" + currentSettings.theme;
      if (root.className !== themeCls) {
        root.className = themeCls;
      }
      var bodyCls = "mo-theme-" + currentSettings.theme;
      if (doc !== global.document && doc.body && doc.body.className !== bodyCls) {
        doc.body.className = bodyCls;
      }

      if (currentSettings.overlayStyle === "bar") {
        setHidden(panel, true);
        setHidden(barWrap, false);
        var sig = currentSettings.topBarItems.join("|");
        if (sig !== lastBarSig) {
          lastBarSig = sig;
          rebuildBar(currentSettings.topBarItems);
        }
        updateBarValues(currentView);
      } else {
        setHidden(barWrap, true);
        setHidden(panel, false);
        updatePanel(currentView, currentSettings);
      }
      updateMobs(currentView, currentSettings);
      setText(noticeEl, currentView.notice || "");
      setHidden(noticeEl, !currentView.notice);
    }

    function destroy() {
      if (destroyed) return;
      destroyed = true;
      disarmReset();
      onThumbMouseUp();
      if (root.parentNode) {
        root.parentNode.removeChild(root);
      }
    }

    return {
      update: update,
      destroy: destroy
    };
  }

  global.MesoOverlay = {
    mount: mount,
    size: size
  };
})(window);