// "Race your best": compares the run in progress with the best saved run on the same map. ui.js calls update() each time it draws the Live tab.
(function (root) {
  "use strict";
  const MIN_RUN_S = 180;          // a shorter saved run is too lucky or unlucky to be worth racing
  const num = v => typeof v === "number" && isFinite(v);
  const whole = v => Math.round(v).toLocaleString("en-AU");
  const $ = id => document.getElementById(id);
  const say = (el, s) => { if (el.textContent !== s) el.textContent = s; };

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
    const chip = $("race-" + kind + "-delta"), line = $("race-" + kind + "-best");
    const then = ghost && num(now) ? rateAt(ghost, seconds, field) : null;
    chip.hidden = then === null;
    if (then !== null) {
      const d = now - then;
      say(chip, (d >= 0 ? "▲ " + whole(d) + "/hr ahead" : "▼ " + whole(-d) + "/hr behind"));
      chip.classList.toggle("is-behind", d < 0);
    }
    say(line, ghost ? "Best here: " + whole(ghost[field]) + "/hr" : "");
    return then === null ? null : now - then;
  }

  function update(view, runs) {
    const exp = view.exp || {}, mesos = view.mesos || {}, game = view.game || {}, seconds = view.durationS || 0;
    const map = view.map && view.map.name;
    const ghosts = { exp: best(runs, view, "expPerHour"), mesos: best(runs, view, "mesosPerHour") };
    const ahead = lane("exp", ghosts.exp, exp.perHour, seconds, "expPerHour");
    lane("mesos", ghosts.mesos, mesos.perHour, seconds, "mesosPerHour");

    say($("race-map"), map || (view.capturing ? "Reading the map..." : "Ready when you are"));
    say($("race-vs"), ghosts.exp || ghosts.mesos ? "Racing your best run" : map ? "First run here: save it, and next time you race it" : "Race your best");
    const pill = $("race-pill");
    pill.hidden = ahead === null;
    if (ahead !== null) { say(pill, ahead >= 0 ? "Ahead of your best" : "Behind your best"); pill.classList.toggle("is-behind", ahead < 0); }

    // the level track: how far this run has moved you, and where your best run's pace would have put you by now
    const gain = $("race-gain"), mark = $("race-ghost");
    const now = num(game.expPct) ? Math.max(0, Math.min(100, game.expPct)) : null;
    const gained = num(exp.pctGained) ? exp.pctGained : null;
    const start = now !== null && gained !== null ? Math.max(0, now - gained) : null;          // 0 after a level up
    gain.hidden = start === null || now - start <= 0;
    if (!gain.hidden) { gain.style.left = start.toFixed(2) + "%"; gain.style.width = (now - start).toFixed(2) + "%"; }
    const pace = ghosts.exp && num(ghosts.exp.pctPerHour) && start !== null && gained <= now ? start + ghosts.exp.pctPerHour * seconds / 3600 : null;
    mark.hidden = pace === null || pace > 100;
    if (!mark.hidden) { mark.style.left = pace.toFixed(2) + "%"; mark.classList.toggle("is-right", pace > 80); }
    return ghosts;
  }

  root.MesoRace = { update, best, rateAt };
})(typeof window !== "undefined" ? window : globalThis);
