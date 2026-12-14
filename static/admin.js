(function () {
  "use strict";
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function n(x) { return Number(x || 0).toLocaleString("en-IN"); }
  var num = n;
  function rs(x) { return "₹" + Math.round(x || 0).toLocaleString("en-IN"); }
  function post(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
      .then(function () { refresh(); });
  }
  var ST = null;

  // ---------- alarm sound ----------
  var alarm = $("alarm"), unlocked = false;
  function unlock() {        // browsers only allow audio after a click on the page
    if (unlocked) return;
    alarm.muted = true;
    var p = alarm.play();
    if (p && p.then) p.then(function () { alarm.pause(); alarm.currentTime = 0; alarm.muted = false; unlocked = true; })
      .catch(function () { alarm.muted = false; });
  }
  document.addEventListener("click", unlock, true);
  function syncAlarm() {
    var want = ST && ST.risk && !ST.crashed;
    if (want && alarm.paused) { var p = alarm.play(); if (p && p.catch) p.catch(function () { unlocked = false; }); }
    if (!want && !alarm.paused) { alarm.pause(); alarm.currentTime = 0; }
  }
  $("restartBtn").onclick = function () { post("/api/admin/restart"); };
  $("ttSave").onclick = function () {
    var body = { mode: $("ttMode").value };
    if ($("ttKey").value.trim()) body.key = $("ttKey").value.trim();
    post("/api/admin/timetable", body);
    $("ttKey").value = "";
  };

  // ---------- controls ----------
  $("algoBtn").onclick = function () { if (ST) post("/api/admin/set", { algorithm: !ST.cfg.algorithm }); };
  function bindNum(id, key) {
    $(id).onchange = function () { var o = {}; o[key] = +this.value; post("/api/admin/set", o); };
  }
  bindNum("workers", "workers"); bindNum("threshold", "bot_threshold"); bindNum("crashq", "crash_queue");
  $("rushBtn").onclick = function () { post("/api/admin/rush", { users: +$("users").value, delay: 5 }); };
  $("stopBtn").onclick = function () { post("/api/admin/stop"); };
  $("resetBtn").onclick = function () { if (confirmReset()) post("/api/admin/reset"); };
  var resetArmed = 0;
  function confirmReset() {   // two clicks within 3 s, avoids browser confirm() dialogs
    if (Date.now() - resetArmed < 3000) { resetArmed = 0; $("resetBtn").textContent = "Reset all"; return true; }
    resetArmed = Date.now(); $("resetBtn").textContent = "Click again to reset";
    setTimeout(function () { $("resetBtn").textContent = "Reset all"; }, 3000);
    return false;
  }
  $("devices").addEventListener("click", function (e) {
    var b = e.target.closest("[data-unblock]");
    if (b) post("/api/admin/unblock", { device_id: b.getAttribute("data-unblock") });
  });
  function setIfIdle(id, v) { var el = $(id); if (document.activeElement !== el) el.value = v; }

  // ---------- charts ----------
  function chart(id, series, opts) {
    var cv = $(id), dpr = window.devicePixelRatio || 1;
    var w = cv.clientWidth, h = cv.clientHeight;
    if (cv.width !== w * dpr) { cv.width = w * dpr; cv.height = h * dpr; }
    var g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    var L = 38, R = 6, T = 6, B = 16, pw = w - L - R, ph = h - T - B;
    var max = opts.min || 10;
    series.forEach(function (s) { s.data.forEach(function (v) { if (v > max) max = v; }); });
    if (opts.line) max = Math.max(max, opts.line.v * 1.15);
    var step = Math.pow(10, Math.floor(Math.log10(max))), nice = Math.ceil(max / step) * step;
    if (nice / step <= 2) step /= 2;
    g.font = "10px Menlo, Consolas, monospace"; g.textAlign = "right"; g.textBaseline = "middle";
    for (var y = 0; y <= nice + 1e-9; y += step) {
      var py = T + ph - ph * y / nice;
      g.strokeStyle = "#20262c"; g.lineWidth = 1;
      g.beginPath(); g.moveTo(L, Math.round(py) + .5); g.lineTo(w - R, Math.round(py) + .5); g.stroke();
      g.fillStyle = "#5f6b76"; g.fillText(y >= 1000 ? (y / 1000) + "k" : String(Math.round(y)), L - 5, py);
    }
    var N = 120;
    function X(i, len) { return L + pw * (i + (N - len)) / (N - 1); }
    if (opts.line) {
      var ly = T + ph - ph * opts.line.v / nice;
      g.setLineDash([3, 3]); g.strokeStyle = "#7a6020"; g.beginPath(); g.moveTo(L, ly); g.lineTo(w - R, ly); g.stroke(); g.setLineDash([]);
      g.fillStyle = "#a88a3a"; g.textAlign = "left"; g.fillText(opts.line.label, L + 4, ly - 7);
    }
    series.forEach(function (s) {
      var d = s.data; if (!d.length) return;
      g.strokeStyle = s.color; g.lineWidth = s.width || 1.6; g.globalAlpha = s.alpha || 1;
      if (s.dash) g.setLineDash(s.dash);
      g.beginPath();
      d.forEach(function (v, i) { var px = X(i, d.length), py = T + ph - ph * Math.min(v, nice) / nice; if (i) g.lineTo(px, py); else g.moveTo(px, py); });
      g.stroke(); g.setLineDash([]); g.globalAlpha = 1;
    });
    // crash / down shading
    if (opts.down) {
      g.fillStyle = "rgba(181,38,38,.16)";
      opts.down.forEach(function (isDown, i) { if (isDown) g.fillRect(X(i, opts.down.length) - pw / (N - 1) / 2, T, pw / (N - 1), ph); });
    }
    g.fillStyle = "#5f6b76"; g.textAlign = "left"; g.fillText("-2 min", L, h - 6); g.textAlign = "right"; g.fillText("now", w - R, h - 6);
  }

  // ---------- render ----------
  function sum3(o) { return (o.S || 0) + (o.B || 0) + (o.P || 0); }
  function render(s) {
    ST = s;
    $("clock").textContent = s.now;
    $("url").textContent = s.url;
    var h = $("health");
    h.className = "health " + s.health.replace(" ", "_");
    h.textContent = s.health === "CRASHED" ? "SERVER CRASHED" : s.health;
    var bn = $("banner");
    if (s.crashed) {
      var ci = s.crash_info || {};
      bn.className = "banner crash";
      $("bnTitle").textContent = "SERVER CRASHED at " + ci.t + " — NOT SERVING REQUESTS";
      $("bnMsg").textContent = "Queue overflowed past " + n(ci.queue) + " requests. " + n(ci.dropped) + " pending requests were dropped and " + n(ci.lost_pay) +
        " payments were lost in-flight. Every passenger now gets “service unavailable” until the server is restarted.";
      $("restartBtn").classList.remove("hide");
    } else if (s.risk) {
      bn.className = "banner risk";
      $("bnTitle").textContent = "CRASH WARNING — SERVER ABOUT TO CRASH" + (s.risk_eta ? " (~" + Math.ceil(s.risk_eta) + " s)" : "");
      $("bnMsg").textContent = "Queue " + n(s.queue) + " of " + n(s.cfg.crash_queue) + " and rising. " +
        (s.cfg.algorithm ? "" : "Switch ON Smart Tatkal Protection to prevent the crash.");
      $("restartBtn").classList.add("hide");
    } else bn.className = "banner hide";
    syncAlarm();
    var on = s.cfg.algorithm, sw = $("algoBtn");
    sw.className = "switch " + (on ? "on" : "off");
    sw.querySelector(".st").textContent = on ? "ON" : "OFF";
    setIfIdle("workers", s.cfg.workers); setIfIdle("threshold", s.cfg.bot_threshold); setIfIdle("crashq", s.cfg.crash_queue);
    $("capTxt").textContent = "capacity ~" + s.capacity + " req/s";
    var tt = s.timetable;
    if (tt) {
      setIfIdle("ttMode", tt.mode);
      $("ttKey").placeholder = tt.has_key ? "key saved (type to replace)" : "RailRadar API key";
      var line, cls = "";
      if (tt.mode !== "live") line = num(tt.trains) + " real trains, " + num(tt.stations) + " stations: datameet data (2016)";
      else if (!tt.has_key) { line = "Live selected but no API key: using offline timetable"; cls = "err"; }
      else {
        line = "Live: " + tt.calls + " API call" + (tt.calls === 1 ? "" : "s") + " used, " + tt.cached_routes + " route" + (tt.cached_routes === 1 ? "" : "s") + " cached";
        if (tt.last_error) { line += ". Last error: " + tt.last_error + " (fell back to offline)"; cls = "err"; }
        else if (tt.last_ok) { line += ". Last OK " + tt.last_ok; cls = "ok"; }
      }
      $("ttTxt").textContent = line; $("ttTxt").className = "muted " + cls;
    }
    $("rushTxt").textContent = s.rush ? (s.rush.starts_in > 0 ? "Rush starts in " + Math.ceil(s.rush.starts_in) + " s" : "Active: " + n(s.rush.active) + " users") : "Idle";

    var last = s.series[s.series.length - 1] || { recv: {}, served: {}, failed: 0, p95: 0 };
    $("kIn").textContent = n(sum3(last.recv));
    $("kOut").textContent = n(sum3(last.served));
    $("kFail").textContent = n(last.failed); $("kFail").className = last.failed ? "bad" : "";
    $("kQ").textContent = n(s.queue); $("kQp").textContent = "pred " + n(s.pred);
    $("kLat").textContent = n(last.p95);
    var po = 0, pf = 0;
    s.series.slice(-30).forEach(function (p) { po += p.pay_ok || 0; pf += p.pay_fail || 0; });
    var ps = po + pf ? Math.round(1000 * po / (po + pf)) / 10 : null;
    $("kPay").textContent = ps == null ? "-" : ps;
    $("kPay").className = ps == null ? "" : (ps >= 95 ? "good" : "bad");
    $("kCrash").textContent = s.crashes; $("kCrash").className = s.crashes ? "bad" : "";

    var ser = s.series;
    var down = ser.map(function (p) { return p.health === "CRASHED"; });
    chart("ch1", [
      { data: ser.map(function (p) { return sum3(p.recv); }), color: "#5aa9e6" },
      { data: ser.map(function (p) { return sum3(p.served); }), color: "#4cc38a", width: 2 },
      { data: ser.map(function (p) { return p.failed; }), color: "#ff6b6b" }
    ], { line: { v: s.capacity, label: "server capacity " + s.capacity + "/s" }, down: down });
    chart("ch2", [
      { data: ser.map(function (p) { return p.q; }), color: "#e5b546", width: 2 },
      { data: ser.map(function (p) { return p.pred; }), color: "#e5b546", alpha: .45, dash: [4, 3] }
    ], { line: on ? null : { v: s.cfg.crash_queue, label: "crash point " + s.cfg.crash_queue }, down: down });
    chart("ch3", [{ data: ser.map(function (p) { return p.p95; }), color: "#c792ea", width: 2 }], { min: 100, down: down });

    // A. breakdown
    var NAMES = { S: "Search", B: "Booking", P: "Payment" };
    $("breakdown").innerHTML = ["S", "B", "P"].map(function (t) {
      var x = s.totals[t];
      function c(v, cls) { return "<td class='" + (v ? cls || "" : "z") + "'>" + n(v) + "</td>"; }
      return "<tr><td class='name'>" + NAMES[t] + "</td>" + c(x.recv) + c(x.ok, "g") + c(x.cache, "g") + c(x.timeout, "r") + c(x.crash, "r") +
        c(x.down, "r") + c(x.shed) + c(x.blocked, "r") + "</tr>";
    }).join("");

    // B. devices
    function devRow(d, sim) {
      var col = d.score >= 80 ? "#ff5d5d" : d.score >= 40 ? "#e5b546" : "#4cc38a";
      var tip = "rate " + d.parts[0] + " + timing " + d.parts[1] + " + skipped steps " + d.parts[2];
      return "<tr class='" + (sim ? "sim" : "") + "'><td class='name'>" + esc(d.name) + "</td><td>" + n(d.sent.S) + "</td><td>" + n(d.sent.B) + "</td><td>" + n(d.sent.P) +
        "</td><td class='g'>" + n(sum3(d.ok)) + "</td><td class='" + (d.failed ? "r" : "z") + "'>" + n(d.failed) + "</td><td>" + d.rate + " <span class='muted'>(" + d.peak + ")</span></td><td title='" + tip + "'>" +
        (sim ? "-" : "<span class='bar'><i style='width:" + Math.min(100, d.score) + "%;background:" + col + "'></i></span>" + d.score) +
        "</td><td><span class='st " + d.status + "'>" + d.status + "</span></td><td>" +
        (d.status === "BLOCKED" ? "<button class='b mini' data-unblock='" + esc(d.id) + "'>Unblock</button>" : "") + "</td></tr>";
    }
    var rows = s.devices.map(function (d) { return devRow(d, false); }).join("");
    if (sum3(s.crowd.sent)) rows += devRow(s.crowd, true);
    $("devices").innerHTML = rows || "<tr><td colspan='10' class='muted'>No devices yet. Phones open " + esc(s.url) + "</td></tr>";

    // C. queue
    $("algoState").textContent = on ? "dynamic priority scheduling" : "algorithm OFF: first come, first served";
    var qb = s.queue_by, qmax = Math.max(50, qb.S, qb.B, qb.P);
    var QC = { P: "#4cc38a", B: "#5aa9e6", S: "#7d8893" };
    $("qbars").innerHTML = ["P", "B", "S"].map(function (t) {
      return "<div class='qrow'><span>" + NAMES[t] + "</span><div class='qb'><i style='width:" + (100 * qb[t] / qmax) + "%;background:" + QC[t] + "'></i></div><span>" + n(qb[t]) + "</span></div>";
    }).join("");
    var tail = ser.slice(-5), tot = { S: 0, B: 0, P: 0 };
    tail.forEach(function (p) { tot.S += p.served.S; tot.B += p.served.B; tot.P += p.served.P; });
    var all = sum3(tot) || 1;
    $("share").textContent = "Served in last 5 s:  payment " + Math.round(100 * tot.P / all) + "%  |  booking " + Math.round(100 * tot.B / all) +
      "%  |  search " + Math.round(100 * tot.S / all) + "%" + (last.cache ? "   (searches from cache: " + n(last.cache) + "/s)" : "");

    // D. money
    var m = s.money;
    $("mDeb").textContent = n(m.debited_n); $("mDebA").textContent = rs(m.debited_amt);
    $("mConf").textContent = n(m.confirmed_n); $("mConfA").textContent = rs(m.confirmed_amt);
    $("mStuck").textContent = n(m.stuck_n); $("mStuckA").textContent = rs(m.stuck_amt);
    $("mRef").textContent = n(m.refunded_n); $("mRefA").textContent = rs(m.refunded_amt);
    $("mDbl").textContent = n(m.double_n);

    // log
    $("log").innerHTML = s.events.map(function (e) {
      return "<div><span class='tm'>" + e.t + "</span><span class='lv " + e.level + "'>" + e.level + "</span>" + esc(e.msg) + "</div>";
    }).join("");
  }

  var busy = false;
  function refresh() {
    if (busy) return;
    busy = true;
    fetch("/api/admin/state", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (s) { busy = false; render(s); })
      .catch(function () { busy = false; $("health").className = "health DOWN"; $("health").textContent = "NO CONNECTION"; });
  }
  setInterval(refresh, 700);
  window.addEventListener("resize", function () { if (ST) render(ST); });
  refresh();
})();
