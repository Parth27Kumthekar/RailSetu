(function () {
  "use strict";

  // ---------- helpers ----------
  var mem = {};
  function sget(k) { try { return localStorage.getItem(k); } catch (e) { return mem[k] || null; } }
  function sset(k, v) { try { localStorage.setItem(k, v); } catch (e) { mem[k] = v; } }
  function jget(k, d) { try { return JSON.parse(sget(k)) || d; } catch (e) { return d; } }
  function $(id) { return document.getElementById(id); }
  function $$(sel, el) { return [].slice.call((el || document).querySelectorAll(sel)); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function inr(n, dec) { return "₹" + Number(n).toLocaleString("en-IN", { minimumFractionDigits: dec ? 2 : 0, maximumFractionDigits: dec ? 2 : 0 }); }
  function num(n) { return Number(n || 0).toLocaleString("en-IN"); }
  function uid() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 10); }
  function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function addDays(isoStr, n) { var d = new Date(isoStr + "T00:00:00"); d.setDate(d.getDate() + n); return iso(d); }
  function fmtDate(s, short) {
    var d = new Date(s + "T00:00:00");
    return d.toLocaleDateString("en-GB", short ? { weekday: "short", day: "2-digit", month: "short" } : { weekday: "short", day: "2-digit", month: "short", year: "numeric" });
  }
  function mins(hhmm) { var p = hhmm.split(":"); return +p[0] * 60 + +p[1]; }
  function durTxt(d) { var p = d.split(":"); return +p[0] + "h " + p[1] + "m"; }
  var toastT;
  function toast(msg) { var t = $("toast"); t.textContent = msg; t.classList.remove("hide"); clearTimeout(toastT); toastT = setTimeout(function () { t.classList.add("hide"); }, 3200); }

  var S = { device: sget("rs_dev"), name: sget("rs_name"), meta: null, q: null, res: null, train: null, cls: null,
            booking: null, idem: null, holdTimer: null, quota: "TQ", clsFilter: "ALL" };

  function api(path, body, timeoutMs) {
    var ctrl = window.AbortController ? new AbortController() : null;
    var to = setTimeout(function () { if (ctrl) ctrl.abort(); }, timeoutMs || 16000);
    var opt = { method: body ? "POST" : "GET", headers: { "Content-Type": "application/json", "X-Device-Id": S.device || "" } };
    if (body) opt.body = JSON.stringify(body);
    if (ctrl) opt.signal = ctrl.signal;
    return fetch(path, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { clearTimeout(to); return { status: r.status, data: d }; });
    }).catch(function () { clearTimeout(to); return { status: 0, data: {} }; });
  }
  function rejoin() {
    if (!S.name) return Promise.resolve(false);
    return api("/api/join", { name: S.name, device_id: S.device }).then(function (r) { return r.status === 200; });
  }

  // ---------- navigation ----------
  var VIEWS = ["home", "trains", "pax", "pay", "result", "pnr", "mine", "test"];
  var NAVMAP = { trains: "home", pax: "home", pay: "home", result: "home" };
  function show(v) {
    VIEWS.forEach(function (x) { $("v-" + x).classList.toggle("hide", x !== v); });
    var key = NAVMAP[v] || v;
    $$("[data-go]").forEach(function (a) { if (a.closest(".links") || a.closest(".bottom")) a.classList.toggle("on", a.getAttribute("data-go") === key); });
    window.scrollTo(0, 0);
    if (v === "mine") loadMine();
    if (v === "home") renderRecent();
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest("[data-go]");
    if (!a) return;
    e.preventDefault();
    if (!S.name) return openLogin();
    show(a.getAttribute("data-go"));
  });
  function loading(on, txt) { $("loading").classList.toggle("hide", !on); $("loadTxt").textContent = txt || "Please wait..."; }
  function renderSteps() {
    var names = ["Select train", "Passengers", "Payment", "Ticket"];
    $$(".steps").forEach(function (el) {
      var cur = +el.getAttribute("data-step");
      el.innerHTML = names.map(function (n, i) {
        var c = i + 1 < cur ? "done" : (i + 1 === cur ? "cur" : "");
        return '<span class="' + c + '">' + n + "</span>";
      }).join("");
    });
  }

  // ---------- login ----------
  function setWho() {
    $("who").textContent = S.name || "Log in";
    $("avatar").textContent = S.name ? S.name.trim()[0].toUpperCase() : "?";
  }
  function openLogin() { $("login").classList.remove("hide"); setTimeout(function () { $("loginName").focus(); }, 50); }
  $("acctBtn").onclick = function () {
    if (S.name && !confirmLogout()) return;
    openLogin();
  };
  var logoutArm = 0;
  function confirmLogout() {
    if (Date.now() - logoutArm < 3000) { S.name = null; sset("rs_name", ""); setWho(); return true; }
    logoutArm = Date.now(); toast("Tap your name again to switch user"); return false;
  }
  $("loginBtn").onclick = function () {
    var n = $("loginName").value.trim();
    if (!n) { $("loginErr").textContent = "Please enter your name."; return; }
    $("loginBtn").disabled = true;
    api("/api/join", { name: n, device_id: S.device || uid() }).then(function (r) {
      $("loginBtn").disabled = false;
      if (r.status !== 200) { $("loginErr").textContent = r.data.error || "Server not reachable. Check the Wi-Fi."; return; }
      S.device = r.data.device_id; S.name = r.data.name;
      sset("rs_dev", S.device); sset("rs_name", S.name);
      setWho(); $("login").classList.add("hide"); toast("Welcome, " + S.name);
    });
  };
  $("loginName").onkeydown = function (e) { if (e.key === "Enter") $("loginBtn").click(); };

  // ---------- clock + tatkal bar ----------
  function tick() {
    api("/api/status", null, 4000).then(function (r) {
      if (r.status !== 200) { $("clock").textContent = "Offline"; return; }
      $("clock").textContent = r.data.time;
      var bar = $("tatkalBar"), o = r.data.tatkal_opens_in;
      bar.classList.toggle("hide", !(r.data.down || o != null));     // only shown for live alerts
      if (r.data.down) { bar.classList.add("live"); $("tatkalText").textContent = "Service temporarily unavailable — the server is down. Please try again later."; }
      else if (o != null && o > 0) { bar.classList.add("live"); $("tatkalText").textContent = "Tatkal window opens in 00:" + String(Math.ceil(o)).padStart(2, "0") + " — keep passenger details ready"; }
      else if (o != null) { bar.classList.add("live"); $("tatkalText").textContent = "Tatkal booking is OPEN — heavy traffic, you may be placed in a queue"; }
      else bar.classList.remove("live");
    });
  }
  setInterval(tick, 1000);

  // ---------- request with queue / errors ----------
  function request(path, body, label) {
    var tries = 0;
    function attempt() {
      loading(true, label);
      return api(path, body).then(function (r) {
        loading(false);
        if (r.status === 401) return rejoin().then(function (ok) { return ok ? attempt() : { ok: false, kind: "login" }; });
        if (r.status === 200) return { ok: true, data: r.data };
        if (r.status === 503 && r.data.status === "busy" && tries < 25) { tries++; return waitRoom(r.data.position, r.data.retry_after).then(attempt); }
        if (r.status === 429) return { ok: false, kind: "blocked", data: r.data };
        if (r.status === 503) return { ok: false, kind: "down", data: r.data };
        if (r.status === 504) return { ok: false, kind: "timeout", data: r.data };
        if (r.status === 0) return { ok: false, kind: "network", data: {} };
        return { ok: false, kind: "error", data: r.data };
      });
    }
    return attempt();
  }
  function waitRoom(pos, sec) {
    return new Promise(function (res) {
      $("queue").classList.remove("hide");
      $("qPos").textContent = num(pos);
      var left = sec || 5;
      $("qSec").textContent = left;
      var iv = setInterval(function () {
        left--; $("qSec").textContent = Math.max(0, left);
        if (left <= 0) { clearInterval(iv); $("queue").classList.add("hide"); res(); }
      }, 1000);
    });
  }
  var FAIL = {
    down: ["warn", "Service temporarily unavailable", "Our servers are facing very heavy load right now. Please try again in a little while.", "HTTP 503"],
    timeout: ["warn", "Request timed out", "The server took too long to respond. Please try again.", "HTTP 504"],
    blocked: ["bad", "Access blocked", "Unusual automated activity was detected from this device, so further requests have been blocked.", "HTTP 429"],
    network: ["warn", "Can't reach RailSetu", "Make sure this phone is on the same Wi-Fi or hotspot as the server.", "NETWORK"],
    login: ["warn", "Session expired", "Please log in again.", "HTTP 401"],
    error: ["bad", "Something went wrong", "Please try again.", "ERROR"]
  };
  function statusBlock(kind, title, text) {
    var ic = kind === "ok" ? "ic-ok" : kind === "bad" ? "ic-x" : "ic-warn";
    return '<div class="status ' + kind + '"><i class="ic ' + ic + '"></i><h3>' + title + "</h3><p>" + text + "</p></div>";
  }
  function failHtml(kind, extra, actions) {
    var f = FAIL[kind] || FAIL.error;
    return statusBlock(f[0], f[1], f[2]) + (extra || "") +
      '<div class="actions">' + (actions || '<button class="cta" data-go="home">Back to search</button>') + "</div>" +
      '<div class="ref">Ref ' + f[3] + " · " + new Date().toLocaleTimeString("en-GB") + "</div>";
  }
  function showFail(kind, extra, actions) {
    $("resSteps").classList.add("hide");
    $("resultBox").innerHTML = failHtml(kind, extra, actions);
    show("result");
  }

  // ---------- home / search ----------
  function initMeta() {
    api("/api/meta").then(function (r) {
      if (r.status !== 200) { setTimeout(initMeta, 2000); return; }
      S.meta = r.data;
      setStation("fFrom", r.data.defaults.from.code, r.data.defaults.from.name);
      setStation("fTo", r.data.defaults.to.code, r.data.defaults.to.name);
      var tt = r.data.timetable;
      $("ttInfo").textContent = tt.live ? "Live schedules on" : "Real timetable · " + num(tt.trains) + " trains · " + num(tt.stations) + " stations";
      $("ttInfo").classList.toggle("live", !!tt.live);
      $("fCls").innerHTML = '<option value="ALL">All classes</option>' + Object.keys(r.data.classes).map(function (c) {
        return '<option value="' + c + '">' + esc(r.data.classes[c]) + "</option>";
      }).join("");
      $("quotaPills").innerHTML = Object.keys(r.data.quotas).map(function (q) {
        return '<button data-q="' + q + '" class="' + (q === "TQ" ? "tq " : "") + (q === S.quota ? "on" : "") + '">' + esc(r.data.quotas[q]) + "</button>";
      }).join("");
      $("fDate").value = iso(new Date(Date.now() + 864e5));
      renderRecent();
    });
  }
  $("quotaPills").addEventListener("click", function (e) {
    var b = e.target.closest("[data-q]"); if (!b) return;
    S.quota = b.getAttribute("data-q");
    $$("#quotaPills button").forEach(function (x) { x.classList.toggle("on", x === b); });
  });
  $$(".quick a").forEach(function (a) {
    a.onclick = function (e) { e.preventDefault(); $("fDate").value = iso(new Date(Date.now() + 864e5 * +a.getAttribute("data-day"))); };
  });
  // ---------- station autocomplete ----------
  function setStation(id, code, name) { var el = $(id); el.value = name + " · " + code; el.dataset.code = code; el.dataset.name = name; }
  function bindAuto(id) {
    var el = $(id), list = $(id + "L"), timer = null, items = [], hl = 0, prev = null, seq = 0;
    function close() { list.classList.add("hide"); }
    function draw(title) {
      if (!items.length) { list.innerHTML = '<div class="none">No station found. Try the city name or station code.</div>'; return; }
      list.innerHTML = (title ? '<div class="ach">' + title + "</div>" : "") + items.map(function (s, i) {
        var sub = s.near ? s.near : [s.state, s.trains ? s.trains + " trains stop here" : ""].filter(Boolean).join(" · ");
        return '<a data-i="' + i + '" class="' + (i === hl ? "hl" : "") + (s.near ? " near" : "") + '"><div><b>' + esc(s.name) + "</b><span>" + esc(sub) +
          "</span></div><em>" + s.code + "</em></a>";
      }).join("");
    }
    function lookup(q) {
      var my = ++seq;
      api("/api/stations?q=" + encodeURIComponent(q), null, 5000).then(function (r) {
        if (my !== seq) return;                          // a newer keystroke already asked
        items = (r.data && r.data.stations) || []; hl = 0;
        draw(q ? "" : "Popular stations"); list.classList.remove("hide");
      });
    }
    function pick(i) { var s = items[i]; if (!s) return; setStation(id, s.code, s.name); prev = null; close(); el.blur(); }
    // tapping the box clears it, so typing never gets appended to the old station (phones ignore select())
    el.addEventListener("focus", function () {
      if (el.dataset.code) prev = { code: el.dataset.code, name: el.dataset.name };
      el.value = ""; el.dataset.code = "";
      lookup("");
    });
    el.addEventListener("input", function () {
      el.dataset.code = "";
      clearTimeout(timer);
      var q = el.value.trim();
      timer = setTimeout(function () { lookup(q); }, q ? 120 : 0);
    });
    el.addEventListener("keydown", function (e) {
      if (list.classList.contains("hide")) return;
      if (e.key === "ArrowDown") { hl = Math.min(items.length - 1, hl + 1); draw(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { hl = Math.max(0, hl - 1); draw(); e.preventDefault(); }
      else if (e.key === "Enter") { pick(hl); e.preventDefault(); }
      else if (e.key === "Escape") el.blur();
    });
    list.addEventListener("mousedown", function (e) { var a = e.target.closest("[data-i]"); if (a) { e.preventDefault(); pick(+a.getAttribute("data-i")); } });
    el.addEventListener("blur", function () {
      setTimeout(close, 150);
      if (el.dataset.code) return;
      if (items.length && el.value.trim().length >= 2) pick(0);          // typed text -> best match
      else if (prev) setStation(id, prev.code, prev.name);              // nothing chosen -> restore
    });
  }
  bindAuto("fFrom"); bindAuto("fTo");
  $("swap").onclick = function () {
    var a = $("fFrom").dataset, b = $("fTo").dataset, ac = a.code, an = a.name;
    if (b.code) setStation("fFrom", b.code, b.name);
    if (ac) setStation("fTo", ac, an);
  };
  $$(".tab").forEach(function (t) {
    t.onclick = function () {
      $$(".tab").forEach(function (x) { x.classList.toggle("on", x === t); });
      $("tab-book").classList.toggle("hide", t.getAttribute("data-tab") !== "book");
      $("tab-pnr").classList.toggle("hide", t.getAttribute("data-tab") !== "pnr");
    };
  });
  $("searchBtn").onclick = function () {
    if (!S.name) return openLogin();
    var q = { from: $("fFrom").dataset.code, to: $("fTo").dataset.code, from_name: $("fFrom").dataset.name, to_name: $("fTo").dataset.name,
              date: $("fDate").value, cls: $("fCls").value, quota: S.quota };
    if (!q.from || !q.to) return toast("Please pick stations from the suggestions list");
    if (q.from === q.to) return toast("From and To stations cannot be the same");
    if (!q.date) return toast("Please choose a journey date");
    doSearch(q);
  };
  function doSearch(q) {
    request("/api/search", q, "Finding trains...").then(function (r) {
      if (!r.ok) return showFail(r.kind);
      if (r.data.ok === false) return toast(r.data.error);
      q.from_name = r.data.from_name; q.to_name = r.data.to_name;
      S.q = q; S.res = r.data; S.clsFilter = q.cls || "ALL";
      saveRecent(q);
      renderTrains();
    });
  }
  function saveRecent(q) {
    var list = jget("rs_recent", []).filter(function (x) { return !(x.from === q.from && x.to === q.to && x.date === q.date && x.quota === q.quota); });
    list.unshift(q);
    sset("rs_recent", JSON.stringify(list.slice(0, 6)));
  }
  function renderRecent() {
    var list = jget("rs_recent", []);
    if (!list.length || !S.meta) { $("recentWrap").classList.add("hide"); return; }
    $("recentWrap").classList.remove("hide");
    $("recentList").innerHTML = list.map(function (q, i) {
      return '<div class="rcard" data-r="' + i + '"><b>' + esc(q.from_name || q.from) + " <em>→</em> " + esc(q.to_name || q.to) + "</b><span>" + fmtDate(q.date, true) + " · " + esc(S.meta.quotas[q.quota]) + "</span></div>";
    }).join("");
  }
  $("recentList").addEventListener("click", function (e) {
    var c = e.target.closest("[data-r]"); if (!c) return;
    if (!S.name) return openLogin();
    var q = jget("rs_recent", [])[+c.getAttribute("data-r")];
    if (q.date < iso(new Date())) q.date = iso(new Date(Date.now() + 864e5));
    if (q.from_name) { setStation("fFrom", q.from, q.from_name); setStation("fTo", q.to, q.to_name); }
    $("fDate").value = q.date;
    doSearch(q);
  });

  // PNR
  function pnrLookup(inp, out) {
    var p = $(inp).value.trim();
    if (!/^\d{10}$/.test(p)) return toast("PNR must be 10 digits");
    api("/api/pnr?pnr=" + p).then(function (r) {
      if (r.status !== 200) { $(out).innerHTML = '<div class="empty"><b>PNR not found</b>Please check the number and try again.</div>'; }
      else $(out).innerHTML = ticketHtml(r.data.booking);
      if (out === "pnrOut") return;
      show("pnr");
    });
  }
  $("pnrBtn").onclick = function () { if (!S.name) return openLogin(); $("pnrIn2").value = $("pnrIn").value; show("pnr"); pnrLookup("pnrIn2", "pnrOut"); };
  $("pnrBtn2").onclick = function () { pnrLookup("pnrIn2", "pnrOut"); };

  // ---------- train list ----------
  function renderTrains() {
    var q = S.q, d = S.res;
    $("rbRoute").textContent = d.from_name + "  →  " + d.to_name;
    var src = d.timetable && d.timetable.indexOf("live") === 0 ? "live schedule" : "real timetable";
    $("rbMeta").textContent = fmtDate(q.date) + " · " + S.meta.quotas[q.quota] + " quota · " + d.trains.length + " train" + (d.trains.length === 1 ? "" : "s") + " · " + src;
    var strip = "";
    for (var k = -2; k <= 3; k++) {
      var dd = addDays(q.date, k);
      if (dd < iso(new Date())) continue;
      strip += '<a data-date="' + dd + '" class="' + (k === 0 ? "on" : "") + '"><b>' + new Date(dd + "T00:00:00").toLocaleDateString("en-GB", { day: "2-digit", month: "short" }) +
        "</b>" + new Date(dd + "T00:00:00").toLocaleDateString("en-GB", { weekday: "short" }) + "</a>";
    }
    $("dateStrip").innerHTML = strip;
    var classes = {};
    d.trains.forEach(function (t) { t.classes.forEach(function (c) { classes[c.cls] = 1; }); });
    $("clsFilter").innerHTML = ["ALL"].concat(Object.keys(classes)).map(function (c) {
      return '<a data-cf="' + c + '" class="' + (c === S.clsFilter ? "on" : "") + '">' + (c === "ALL" ? "All classes" : c) + "</a>";
    }).join("");
    if (d.served === "cache") {
      $("cacheNote").innerHTML = '<i class="ic ic-clock"></i>High demand: availability shown as of ' + new Date().toLocaleTimeString("en-GB") + " and is confirmed when you book.";
      $("cacheNote").classList.remove("hide");
    } else $("cacheNote").classList.add("hide");
    S.train = null; S.cls = null;
    drawTrainCards();
    show("trains");
  }
  function drawTrainCards() {
    var list = S.res.trains.slice(), sort = $("sortBy").value;
    function maxAvl(t) { return Math.max.apply(null, t.classes.map(function (c) { return c.avail; })); }
    list.sort(function (a, b) {
      if (sort === "dur") return mins(a.duration) - mins(b.duration);
      if (sort === "avl") return maxAvl(b) - maxAvl(a);
      return mins(a.dep) - mins(b.dep);
    });
    if (!list.length) {
      $("trainList").innerHTML = '<div class="empty"><b>No direct trains on this route</b>Try nearby stations or another date.</div>';
      return;
    }
    var DN = "MTWTFSS";
    $("trainList").innerHTML = list.map(function (t) {
      var cls = t.classes.filter(function (c) { return S.clsFilter === "ALL" || c.cls === S.clsFilter; });
      if (!cls.length) return "";
      var runs = !t.runs ? "" : t.runs.map(function (r, k) { return '<i class="' + (r ? "y" : "") + '">' + DN[k] + "</i>"; }).join("");
      var boxes = cls.map(function (c) {
        var avl = c.status.indexOf("AVL") === 0, low = avl && c.avail < 10, disabled = !avl;
        return '<div class="cbox' + (disabled ? " dis" : "") + '" data-t="' + t.no + '" data-c="' + c.cls + '"><div class="c">' + c.cls + "<em>" + inr(c.fare) +
          '</em></div><div class="a ' + (disabled ? "no" : low ? "low" : "avl") + '">' + esc(c.status) + '</div><div class="n">' + esc(c.name.replace(/ \(.*\)/, "")) + "</div></div>";
      }).join("");
      return '<div class="train" id="tr-' + t.no + '"><div class="tr-h"><div><b>' + esc(t.name) + '</b><span class="no">' + t.no + '</span></div><div class="runs">' + runs + "</div></div>" +
        '<div class="tr-t"><div><div class="t">' + t.dep + '</div><div class="s">' + esc(t.from_name) + '</div></div><div class="line"><span>' + durTxt(t.duration) + " · " + t.distance + " km</span></div>" +
        '<div class="r"><div class="t">' + t.arr + '</div><div class="s">' + esc(t.to_name) + "</div></div></div>" +
        '<div class="cls">' + boxes + '</div><div class="tr-f"><span class="muted" data-hint="' + t.no + '">' + (t.runs_today === false ? "Does not run on the selected date" : "Select a class to continue") +
        '</span><button class="cta" data-book="' + t.no + '" disabled>Book now</button></div></div>';
    }).join("");
  }
  $("sortBy").onchange = drawTrainCards;
  $("clsFilter").addEventListener("click", function (e) {
    var c = e.target.closest("[data-cf]"); if (!c) return;
    S.clsFilter = c.getAttribute("data-cf");
    $$("#clsFilter a").forEach(function (x) { x.classList.toggle("on", x === c); });
    drawTrainCards();
  });
  $("dateStrip").addEventListener("click", function (e) {
    var a = e.target.closest("[data-date]"); if (!a || a.classList.contains("on")) return;
    var q = Object.assign({}, S.q, { date: a.getAttribute("data-date") });
    $("fDate").value = q.date;
    doSearch(q);
  });
  $("trainList").addEventListener("click", function (e) {
    var c = e.target.closest(".cbox");
    if (c) {
      if (c.classList.contains("dis")) return toast("No seats available in this class");
      $$(".cbox.sel").forEach(function (x) { x.classList.remove("sel"); });
      $$("[data-book]").forEach(function (b) { b.disabled = true; b.textContent = "Book now"; });
      $$("[data-hint]").forEach(function (h) { h.textContent = "Select a class to continue"; });
      c.classList.add("sel");
      var no = c.getAttribute("data-t");
      S.train = S.res.trains.filter(function (t) { return t.no === no; })[0];
      S.cls = c.getAttribute("data-c");
      var cl = S.train.classes.filter(function (x) { return x.cls === S.cls; })[0];
      var btn = document.querySelector('[data-book="' + no + '"]');
      btn.disabled = false; btn.textContent = "Book " + S.cls + " · " + inr(cl.fare);
      document.querySelector('[data-hint="' + no + '"]').textContent = cl.name + ", per passenger";
      return;
    }
    var b = e.target.closest("[data-book]");
    if (b && !b.disabled) startPax();
  });

  // ---------- passengers ----------
  function journeyCard(name, no, clsName, quotaName, from, dep, to, arr, date, extra) {
    return "<b>" + esc(name) + " · " + no + '</b><div class="jrow"><div><div class="t">' + dep + '</div><div class="muted">' + esc(from) +
      '</div></div><div class="line"><span>' + fmtDate(date, true) + '</span></div><div style="text-align:right"><div class="t">' + (arr || "--") + '</div><div class="muted">' + esc(to) +
      '</div></div></div><div class="tagrow"><span>' + esc(clsName) + "</span><span>" + esc(quotaName) + " quota</span>" + (extra || "") + "</div>";
  }
  function paxCard(i, name) {
    return '<div class="pax"><div class="pax-h"><span>Passenger ' + i + "</span>" + (i > 1 ? '<a class="rm">Remove</a>' : "") + "</div>" +
      '<div class="pgrid"><div class="fld"><label>Full name</label><input class="pn" maxlength="30" value="' + esc(name || "") + '" placeholder="As on ID card"></div>' +
      '<div class="fld"><label>Age</label><input class="pa" inputmode="numeric" maxlength="3" placeholder="Age"></div></div>' +
      '<div class="pgrid2"><div class="fld"><label>Gender</label><div class="seg three"><button data-g="M" class="on">Male</button><button data-g="F">Female</button><button data-g="T">Other</button></div></div>' +
      '<div class="fld"><label>Berth / seat preference</label><select class="pp"><option value="">No preference</option><option>Lower</option><option>Middle</option><option>Upper</option><option>Side Lower</option><option>Window</option></select></div></div></div>';
  }
  function maxPax() { return S.q.quota === "TQ" ? 4 : 6; }
  function updPaxFare() {
    var cl = S.train.classes.filter(function (x) { return x.cls === S.cls; })[0];
    var n = $("paxList").children.length;
    $("paxFare").textContent = inr(cl.fare * n) + "+";
    $("paxMax").textContent = n + " of " + maxPax();
  }
  function startPax() {
    var t = S.train, cl = t.classes.filter(function (x) { return x.cls === S.cls; })[0];
    $("paxJourney").innerHTML = journeyCard(t.name, t.no, cl.name, S.meta.quotas[S.q.quota], t.from_name, t.dep, t.to_name, t.arr, S.q.date, '<span style="color:#13804a">' + esc(cl.status) + "</span>");
    $("paxList").innerHTML = paxCard(1, S.name);
    $("agree").checked = false;
    updPaxFare();
    show("pax");
  }
  $("addPax").onclick = function () {
    var n = $("paxList").children.length;
    if (n >= maxPax()) return toast("Maximum " + maxPax() + " passengers allowed for this quota");
    $("paxList").insertAdjacentHTML("beforeend", paxCard(n + 1));
    updPaxFare();
  };
  $("paxList").addEventListener("click", function (e) {
    if (e.target.classList.contains("rm")) {
      e.target.closest(".pax").remove();
      $$("#paxList .pax-h span").forEach(function (s, i) { s.textContent = "Passenger " + (i + 1); });
      updPaxFare();
    }
    var g = e.target.closest("[data-g]");
    if (g) { e.preventDefault(); $$("[data-g]", g.parentNode).forEach(function (x) { x.classList.toggle("on", x === g); }); }
  });
  $("bookBtn").onclick = function () {
    var pax = $$("#paxList .pax").map(function (p) {
      var g = p.querySelector("[data-g].on");
      return { name: p.querySelector(".pn").value.trim(), age: p.querySelector(".pa").value.trim(), gender: g ? g.getAttribute("data-g") : "M", pref: p.querySelector(".pp").value };
    });
    if (pax.some(function (p) { return !p.name || !/^\d+$/.test(p.age); })) return toast("Please enter name and age for every passenger");
    if (!/^\d{10}$/.test($("mobile").value)) return toast("Please enter a valid 10 digit mobile number");
    if (!$("agree").checked) return toast("Please confirm the passenger details");
    var q = S.q;
    request("/api/book", { train: S.train.no, cls: S.cls, quota: q.quota, from: q.from, to: q.to, date: q.date, passengers: pax, mobile: $("mobile").value },
      "Checking availability and holding your seats...").then(function (r) {
        if (!r.ok) return showFail(r.kind);
        if (r.data.ok === false) return toast(r.data.error);
        S.booking = r.data.booking; S.idem = uid();
        var mine = jget("rs_bookings", []); mine.unshift(S.booking.id); sset("rs_bookings", JSON.stringify(mine.slice(0, 20)));
        startPay();
      });
  };

  // ---------- payment ----------
  function fareRows(f) {
    function row(a, b, cls) { return '<div class="fr ' + (cls || "") + '"><span>' + a + "</span><span>" + b + "</span></div>"; }
    return row("Base fare × " + f.pax, inr(f.base * f.pax, 1)) + row("Reservation charges", inr(f.reservation * f.pax, 1)) +
      (f.superfast ? row("Superfast charges", inr(f.superfast * f.pax, 1)) : "") + (f.tatkal ? row("Tatkal charges", inr(f.tatkal * f.pax, 1)) : "") +
      (f.gst ? row("GST (5%)", inr(f.gst, 1)) : "") + row("Convenience fee", inr(f.convenience, 1)) + row("Total amount", inr(f.total, 1), "tot");
  }
  var PM_FIELDS = { UPI: '<label>UPI ID</label><input value="demo@upi">', CARD: '<label>Card number</label><input inputmode="numeric" value="4111 1111 1111 1111">',
                    NB: '<label>Bank</label><select><option>State Bank</option><option>HDFC Bank</option><option>ICICI Bank</option><option>Bank of Maharashtra</option></select>',
                    WALLET: '<label>Wallet mobile</label><input inputmode="numeric" placeholder="10 digit mobile">' };
  $("methods").addEventListener("change", function (e) {
    $$("#methods .m").forEach(function (m) { m.classList.toggle("on", m.querySelector("input").checked); });
    $("pmField").innerHTML = PM_FIELDS[e.target.value];
  });
  function startPay() {
    var b = S.booking;
    $("payJourney").innerHTML = journeyCard(b.train_name, b.train, b.cls_name, b.quota_name, b.from_name, b.dep, b.to_name, b.arr, b.date,
      "<span>" + b.passengers.length + " passenger" + (b.passengers.length > 1 ? "s" : "") + "</span>");
    $("fareTbl").innerHTML = fareRows(b.fare);
    $("payTotal").textContent = inr(b.fare.total, 1);
    $("payBtn").disabled = false;
    var total = b.hold_left, end = Date.now() + total * 1000;
    clearInterval(S.holdTimer);
    function upd() {
      var s = Math.max(0, Math.round((end - Date.now()) / 1000));
      $("holdTxt").textContent = Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
      $("holdRing").style.setProperty("--p", (100 * s / 300) + "%");
      if (!s) clearInterval(S.holdTimer);
    }
    upd(); S.holdTimer = setInterval(upd, 500);
    show("pay");
  }
  function doPay() {
    var b = S.booking;
    $("payBtn").disabled = true;
    var pm = document.querySelector('input[name="pm"]:checked').value;
    request("/api/pay", { booking_id: b.id, idem_key: S.idem, method: pm }, "Processing payment. Please don't press back or refresh.")
      .then(function (r) {
        $("payBtn").disabled = false;
        if (r.ok && r.data.ok !== false) { clearInterval(S.holdTimer); return showTicket(r.data.booking, r.data.duplicate); }
        if (r.ok) return toast(r.data.error);
        var debited = r.data && r.data.debited;
        var extra = debited ? '<div class="alert warn"><b>' + inr(b.fare.total, 1) + " may have been debited from your account.</b> If your ticket is not issued, the amount will be refunded automatically. Check My Bookings for the latest status.</div>" : "";
        var acts = '<button class="cta" id="retryPay">Retry payment</button>' + (debited ? '<button class="ghost" data-go="mine">My Bookings</button>' : '<button class="ghost" data-go="home">New search</button>');
        showFail(r.kind, extra, acts);
        $("retryPay").onclick = function () { show("pay"); doPay(); };   // same idempotency key
      });
  }
  $("payBtn").onclick = doPay;

  // ---------- ticket ----------
  function ticketHtml(b) {
    var ok = b.status === "CONFIRMED";
    var pax = b.passengers.map(function (p, i) {
      return '<div class="p"><div><b>' + esc(p.name) + "</b><br><span>" + p.age + " yrs · " + ({ M: "Male", F: "Female", T: "Other" }[p.gender] || p.gender) + "</span></div>" +
        (ok ? '<span class="seat">' + esc((p.seat || "").replace("CNF/", "")) + "</span>" : '<span class="badge ' + b.status + '">' + statusLabel(b.status) + "</span>") + "</div>";
    }).join("");
    return '<div class="ticket"><div class="tk-h"><div><span>PNR</span><div class="pnr">' + (b.pnr || "----------") + '</div></div><div class="stamp">' + (ok ? "CONFIRMED" : statusLabel(b.status).toUpperCase()) + "</div></div>" +
      '<div class="tk-b">' + journeyCard(b.train_name, b.train, b.cls_name, b.quota_name, b.from_name, b.dep, b.to_name, b.arr, b.date) +
      '<div class="kv3"><div><span>Booked by</span><b>' + esc(b.user) + "</b></div><div><span>Total fare</span><b>" + inr(b.fare.total, 1) + "</b></div><div><span>Booking ref</span><b>" + b.id + "</b></div></div></div>" +
      '<div class="tk-perf"></div><div class="tk-b plist">' + pax + "</div></div>";
  }
  function statusLabel(s) {
    return { HELD: "Awaiting payment", PAYMENT_PENDING: "Payment pending", CONFIRMED: "Confirmed", REFUNDED: "Refunded", EXPIRED: "Expired" }[s] || s;
  }
  function showTicket(b, dup) {
    $("resSteps").classList.remove("hide");
    $("resultBox").innerHTML = statusBlock("ok", "Booking confirmed", "Your e-ticket is ready. An SMS would be sent to " + esc(b.mobile) + ".") +
      (dup ? '<div class="alert ok">This payment had already been received, so you were <b>not charged again</b>.</div>' : "") +
      ticketHtml(b) + '<div class="actions"><button class="ghost" onclick="window.print()">Print / Save PDF</button><button class="cta" data-go="home">Book another ticket</button></div>';
    show("result");
  }

  // ---------- my bookings ----------
  function loadMine() {
    var ids = jget("rs_bookings", []);
    if (!ids.length) { $("mineList").innerHTML = '<div class="empty"><b>No bookings yet</b>Your tickets will appear here.</div>'; return; }
    $("mineList").innerHTML = '<div class="empty">Loading your bookings...</div>';
    Promise.all(ids.map(function (id) { return api("/api/booking?id=" + encodeURIComponent(id)); })).then(function (rs) {
      var html = rs.filter(function (r) { return r.status === 200; }).map(function (r) {
        var b = r.data.booking;
        var note = "";
        if (b.status === "PAYMENT_PENDING") note = '<div class="alert warn">Amount debited but ticket not issued yet. It will be confirmed or refunded automatically.</div>';
        if (b.refunds) note += '<div class="alert ok">' + b.refunds + " refund" + (b.refunds > 1 ? "s" : "") + " of failed payment attempts issued.</div>";
        if (b.charges > 1) note += '<div class="alert warn">Charged ' + b.charges + " times for this ticket.</div>";
        return '<div class="bk"><div class="bk-h"><div><b>' + esc(b.from_name) + " → " + esc(b.to_name) + '</b><span class="muted">' + b.train + " " + esc(b.train_name) + " · " + b.cls + " · " + fmtDate(b.date, true) +
          (b.pnr ? " · PNR " + b.pnr : "") + '</span></div><span class="badge ' + b.status + '">' + statusLabel(b.status) + "</span></div>" + note + "</div>";
      }).join("");
      $("mineList").innerHTML = html || '<div class="empty"><b>No bookings found</b>The server may have been reset.</div>';
    });
  }

  // ---------- test mode ----------
  var T = { running: false, left: null, sent: { S: 0, B: 0, P: 0 }, acc: 0, inflight: 0, total: 0, done: 0, shed: 0, blk: 0, iv: null, pollIv: null, pattern: "natural" };
  function counts() { return { S: Math.max(0, +$("cS").value || 0), B: Math.max(0, +$("cB").value || 0), P: Math.max(0, +$("cP").value || 0) }; }
  function updTot() { var c = counts(); $("cTot").textContent = num(c.S + c.B + c.P); }
  ["cS", "cB", "cP"].forEach(function (id) { $(id).oninput = updTot; });
  function setRate(v) {
    $("rate").value = v; $("rateLbl").textContent = v;
    $$("#presets a").forEach(function (a) { a.classList.toggle("on", a.getAttribute("data-rate") === String(v)); });
  }
  $("rate").oninput = function () { setRate(this.value); };
  $("presets").addEventListener("click", function (e) { var a = e.target.closest("[data-rate]"); if (a) setRate(a.getAttribute("data-rate")); });
  $("patternSeg").addEventListener("click", function (e) {
    var b = e.target.closest("[data-p]"); if (!b) return;
    T.pattern = b.getAttribute("data-p");
    $$("#patternSeg button").forEach(function (x) { x.classList.toggle("on", x === b); });
  });
  function pickType() {
    var l = T.left, r = Math.random() * (l.S + l.B + l.P);
    return r < l.S ? "S" : r < l.S + l.B ? "B" : "P";
  }
  function sendTick() {
    if (!T.running) return;
    var rate = +$("rate").value, auto = T.pattern === "auto";
    T.acc += rate / 10;
    var n = Math.floor(T.acc); T.acc -= n;
    var remaining = T.left.S + T.left.B + T.left.P;
    if (remaining <= 0) { if (!T.inflight) stopTest("Finished — all requests sent"); return; }
    n = Math.min(n, remaining);
    if (!n || T.inflight >= 3) return;
    var gap = 1000 / rate, ts = Date.now(), items = [];
    for (var i = 0; i < n; i++) {
      var t = pickType(); T.left[t]--; T.sent[t]++;
      ts += auto ? gap : gap * (-Math.log(1 - Math.random()));
      items.push({ t: t, ts: Math.round(ts) });
    }
    T.done += n; T.inflight++;
    api("/api/load", { items: items }, 8000).then(function (r) {
      T.inflight--;
      if (r.status === 401) { rejoin(); return; }
      if (r.status !== 200) return;
      T.shed += r.data.shed; T.blk += r.data.blocked;
      setStatus(r.data.status);
    });
    renderTest();
  }
  function setStatus(s) {
    var tag = $("tStatus"); tag.textContent = s; tag.className = "badge " + s;
    $("liveCard").classList.toggle("blocked", s === "BLOCKED");
    var m = $("tMsg");
    m.className = "tmsg" + (s === "BLOCKED" || s === "SUSPICIOUS" || s === "ATTACK" ? " bad" : "");
    m.textContent = s === "BLOCKED" ? "The server detected an agent attack from this device and blocked it." :
      s === "SUSPICIOUS" ? "Marked suspicious: requests from this device now get low priority." :
      s === "ATTACK" ? "Attack-level traffic. The server is not protecting itself (algorithm OFF)." : "";
  }
  function renderTest() {
    ["S", "B", "P"].forEach(function (t) { $("s" + t).textContent = num(T.sent[t]); });
    $("tShed").textContent = num(T.shed); $("tBlk").textContent = num(T.blk);
    var pct = T.total ? Math.round(100 * T.done / T.total) : 0;
    $("progBar").style.width = pct + "%";
    if (T.running) $("progTxt").textContent = "Sending " + num(T.done) + " of " + num(T.total) + " (" + pct + "%)";
  }
  function poll() {
    api("/api/me", null, 4000).then(function (r) {
      if (r.status !== 200) return;
      var d = r.data;
      ["S", "B", "P"].forEach(function (t) { $("o" + t).textContent = num(d.ok[t]); });
      $("tOk").textContent = num(d.ok.S + d.ok.B + d.ok.P);
      $("tRate").textContent = d.rate + "/s";
      $("tFail").textContent = num(d.failed);
      setStatus(d.status);
    });
  }
  $("sendBtn").onclick = function () {
    var c = counts(); T.total = c.S + c.B + c.P;
    if (!T.total) return toast("Enter how many requests to send");
    T.left = c; T.sent = { S: 0, B: 0, P: 0 }; T.done = 0; T.shed = 0; T.blk = 0; T.acc = 0; T.inflight = 0; T.running = true;
    $("sendBtn").disabled = true; $("stopBtn").disabled = false;
    clearInterval(T.iv); clearInterval(T.pollIv);
    T.iv = setInterval(sendTick, 100); T.pollIv = setInterval(poll, 1000);
    renderTest();
  };
  function stopTest(msg) {
    T.running = false; clearInterval(T.iv);
    $("sendBtn").disabled = false; $("stopBtn").disabled = true;
    $("progTxt").textContent = msg || "Stopped";
    setTimeout(poll, 1200); setTimeout(function () { clearInterval(T.pollIv); poll(); }, 4000);
  }
  $("stopBtn").onclick = function () { stopTest("Stopped"); };

  // ---------- steam intro + horn, then the hero train rolls in ----------
  // The banner is cropped on narrow screens, so work out where the engine must stop to stay on screen.
  var ENGINE_FRONT = 1270, VB_W = 1600, VB_H = 640;
  function parkOffset() {
    var hero = document.querySelector(".hero");
    var w = hero.clientWidth, h = hero.clientHeight;
    var scale = Math.max(w / VB_W, h / VB_H);
    var cropX = (VB_W * scale - w) / 2 / scale;              // viewBox units hidden on each side
    var visibleRight = VB_W - cropX;
    var margin = Math.max(40, 24 / scale);                   // keep ~24 screen px clear of the edge
    return Math.min(0, Math.round(visibleRight - margin - ENGINE_FRONT));
  }
  function placeTrain() {
    var t = document.getElementById("heroTrain");
    if (t) t.style.transform = "translateX(" + parkOffset() + "px)";
  }
  window.addEventListener("resize", function () {
    if (document.querySelector(".hero.parked")) placeTrain();
  });
  function runTrain() {
    var hero = document.querySelector(".hero"), train = document.getElementById("heroTrain");
    if (!hero || !train) return;
    var end = parkOffset();
    hero.classList.add("run");
    if (train.animate) {
      train.animate([{ transform: "translateX(-1500px)" }, { transform: "translateX(" + end + "px)" }],
                    { duration: 4400, easing: "cubic-bezier(.12,.62,.28,1)", fill: "forwards" });
    } else placeTrain();
    setTimeout(function () { hero.classList.add("slowing"); }, 2700);
    setTimeout(function () {
      placeTrain();
      if (train.getAnimations) train.getAnimations().forEach(function (a) { a.cancel(); });
      hero.classList.remove("run", "slowing"); hero.classList.add("parked");
    }, 4500);
  }
  function intro(done) {
    var el = $("intro"), horn = $("horn"), finished = false;
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { el.remove(); document.body.classList.remove("intro-on"); document.querySelector(".hero").classList.add("parked"); placeTrain(); return done(); }
    // build steam puffs
    var html = "", n = window.innerWidth < 720 ? 16 : 22;
    for (var i = 0; i < n; i++) {
      var s = 45 + Math.random() * 45, x = Math.random() * 100, y = 15 + Math.random() * 85;
      html += '<div class="puff" style="left:' + x + "%;top:" + y + "%;--s:" + s + "vmax;--x0:" + ((Math.random() - .5) * 30) + "vw;--x1:" + ((x - 50) * 0.8) +
        "vw;--dx:" + ((Math.random() - .5) * 6) + "vw;--d:" + (Math.random() * 0.5).toFixed(2) + "s;--d2:" + (Math.random() * 0.35).toFixed(2) + 's"></div>';
    }
    $("steam").innerHTML = html;
    function finish() {
      if (finished) return; finished = true;
      el.classList.add("out");
      document.body.classList.remove("intro-on");
      setTimeout(function () { el.remove(); }, 1900);
      setTimeout(runTrain, 500);
      setTimeout(done, 5200);          // login appears after the train has pulled in
    }
    function blast() {
      // horn must start from a user gesture on most phones; desktop browsers often allow it straight away
      try { horn.currentTime = 0; } catch (e) {}
      var p = horn.play();
      return p && p.then ? p : Promise.resolve();
    }
    requestAnimationFrame(function () { el.classList.add("in"); });
    blast().then(function () {
      setTimeout(finish, 2300);                         // sound allowed: steam, horn, then clear
    }).catch(function () {
      setTimeout(function () { if (!finished) el.classList.add("ask"); }, 900);   // sound blocked: ask for a tap
    });
    el.addEventListener("click", function (e) {
      if (finished) return;
      el.classList.remove("ask");
      blast().catch(function () {});
      setTimeout(finish, 1500);
    });
  }

  // ---------- boot ----------
  renderSteps(); initMeta(); tick(); setWho(); show("home");
  intro(function () {
    if (S.device && S.name) rejoin().then(function (ok) { if (!ok) openLogin(); });
    else openLogin();
  });
})();
