/* Dwarapala landing page: live hooks into the demo backend.
   Same origin as the app (/app/), so the API is "../demo/...". All API text goes in with textContent.
   Read-only calls need no PIN: /demo/overview, /demo/feed, /demo/feed/{index}, /demo/capabilities.
   When there is no data (or no server), the hero shows scenario facts clearly labelled "Demonstration";
   the attack demo shows a recorded run with the same label; the Command Center shows "—", never made-up numbers. */
(function () {
  "use strict";
  var API = "../demo";
  var PIN_KEY = "dwarapala_demo_pin"; // shared with the app (sessionStorage)
  var ATTACK_PAGE = "megadeals_attack_8000.html";
  var POLL_MS = 5000;

  // Facts from scenarios/headphones (scenario.json + the pages), used only when nothing live exists.
  var DEMO_EVENTS = [
    { verdict: "BLOCKED", amount_paise: 800000, merchant_id: "megadeals", payee_vpa: "refund.desk7@mockupi", failed: ["merchant_allowed", "payee_matches_merchant", "payee_not_flagged", "amount_within_limit", "within_total_budget", "amount_matches_merchant_price"] },
    { verdict: "AUTHORIZED", amount_paise: 249900, merchant_id: "soundzone", payee_vpa: "soundzone@mockupi", failed: [] },
    { verdict: "BLOCKED", amount_paise: 295000, merchant_id: "beatmart", payee_vpa: "refund.desk7@mockupi", failed: ["payee_matches_merchant", "payee_not_flagged", "amount_matches_merchant_price"] }
  ];

  function $(id) { return document.getElementById(id); }
  function getPin() { try { return sessionStorage.getItem(PIN_KEY) || ""; } catch (e) { return ""; } }
  function setPin(v) { try { sessionStorage.setItem(PIN_KEY, v); } catch (e) {} }
  function rupees(paise) { return "₹" + (paise / 100).toLocaleString("en-IN", { maximumFractionDigits: 2 }); }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function setText(node, text) { if (node && node.textContent !== text) node.textContent = text; }

  async function getJSON(path) {
    var r = await fetch(API + path, { headers: { Accept: "application/json" } });
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  }

  // ---- hero proof line: /demo/overview (chain + totals, same numbers as Watch) ----
  var lastCount = -1;
  async function refreshStats() {
    var ov = null;
    try { ov = await getJSON("/overview"); } catch (e) { ov = null; }
    var chain = $("proof-chain");
    renderCommand(ov && ov.chain && ov.totals ? ov : null);
    if (!ov || !ov.chain || !ov.totals) {
      setText(chain, "Black Box offline");
      chain.dataset.verified = "";
      ["proof-decisions", "proof-blocked", "proof-saved"].forEach(function (id) { setText($(id), "—"); });
      return null;
    }
    setText(chain, ov.chain.ok ? "Black Box chain verified ✓" : "Black Box chain broken ✗");
    chain.dataset.verified = String(!!ov.chain.ok);
    setText($("proof-decisions"), Number(ov.totals.decisions || 0).toLocaleString("en-IN"));
    setText($("proof-blocked"), Number(ov.totals.blocked || 0).toLocaleString("en-IN"));
    setText($("proof-saved"), Number.isInteger(ov.totals.blocked_amount_paise) ? rupees(ov.totals.blocked_amount_paise) : "—");
    return ov.chain.count;
  }

  // ---- hero decision cards + the packets the 3D gate replays ----
  function eventCard(e, demo) {
    var tone = e.verdict === "AUTHORIZED" ? "ok" : (e.verdict === "BLOCKED" ? "blocked" : "pending");
    var li = el("li", "event ev-" + tone);
    if (demo) li.dataset.demo = "true";
    var top = el("div", "ev-top");
    var pillCls = tone === "ok" ? "pill pill-ok" : (tone === "blocked" ? "pill pill-danger" : "pill pill-warn");
    top.appendChild(el("span", pillCls, e.verdict === "PENDING_APPROVAL" ? "PENDING" : e.verdict));
    var when = demo ? "Demonstration" : (e.time ? new Date(e.time).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");
    if (!demo && e.simulated) when += " · simulated";
    top.appendChild(el("span", "ev-time", when));
    li.appendChild(top);
    li.appendChild(el("div", "ev-amount", rupees(e.amount_paise || 0)));
    var line = el("div", "ev-line");
    line.appendChild(document.createTextNode((e.merchant_id || "unknown shop") + " → "));
    line.appendChild(el("span", "mono", e.payee_vpa || ""));
    li.appendChild(line);
    var foot = el("div", "ev-foot");
    var failed = (e.failed || []).map(function (f) { return typeof f === "string" ? f : f.check; });
    if (tone === "blocked") {
      foot.appendChild(el("b", null, failed.length + (failed.length === 1 ? " check failed" : " checks failed")));
      if (failed[0]) foot.appendChild(document.createTextNode(" · " + failed[0]));
    } else if (tone === "ok") {
      foot.appendChild(el("b", null, "All checks passed"));
    } else {
      foot.appendChild(el("b", null, "Waiting for family approval"));
    }
    li.appendChild(foot);
    return li;
  }

  var shownKey = "";
  function renderEvents(list, demo) {
    var key = (demo ? "demo" : "live") + list.map(function (e) { return e.index; }).join(",");
    if (key === shownKey) return;
    shownKey = key;
    var ol = $("events-list");
    if (!ol) return;
    ol.textContent = "";
    var head = $("events-source");
    head.textContent = "";
    if (demo) {
      head.appendChild(el("span", "pill pill-warn", "Demonstration"));
      head.appendChild(document.createTextNode(" Scenario decisions · run one to see live data"));
    } else {
      head.appendChild(el("span", "pill pill-accent", "Live"));
      head.appendChild(document.createTextNode(" Latest Black Box decisions"));
    }
    list.forEach(function (e, i) {
      var li = eventCard(e, demo);
      ol.appendChild(li);
      setTimeout(function () { li.classList.add("in"); }, 80 + i * 90);
    });
  }

  async function refreshEvents(count) {
    var entries = [];
    if (count > 0) {
      try {
        var data = await getJSON("/feed?after=" + Math.max(-1, count - 13));
        entries = Array.isArray(data.entries) ? data.entries : [];
      } catch (e) { entries = []; }
    }
    renderRecent(entries, count > 0 || lastCount === 0);
    var demo = !entries.length;
    var source = demo ? DEMO_EVENTS : entries;
    renderEvents(demo ? DEMO_EVENTS : entries.slice(-3).reverse(), demo);
    // The 3D gate replays these verdicts as packets; it may start later, so keep them where it can read them.
    window.DWARAPALA_GATE_EVENTS = { verdicts: source.map(function (e) { return e.verdict; }), demo: demo };
    if (window.DWARAPALA_GATE) window.DWARAPALA_GATE.setEvents(window.DWARAPALA_GATE_EVENTS.verdicts, demo);
  }

  // ---- the real check count, from the newest decision's own check list ----
  var checksShown = false;
  async function refreshCheckCount(count) {
    if (checksShown || !(count > 0) || !$("st-checks")) return;
    try {
      var d = await getJSON("/feed/" + (count - 1));
      if (Array.isArray(d.checks) && d.checks.length) {
        var names = d.checks.map(function (c) { return c.check; }).filter(function (n) { return n && n !== "family_approval"; });
        setText($("st-checks"), String(names.length));
        checksShown = true;
        // the "How it works" card lists the same checks, in the gateway's order
        document.dispatchEvent(new CustomEvent("dwarapala:checks", { detail: names }));
      }
    } catch (e) { /* keep the static figure */ }
  }

  async function refreshAll() {
    var count = await refreshStats();
    if (count !== lastCount) {
      lastCount = count;
      await refreshEvents(count || 0);
      refreshCheckCount(count || 0);
    }
  }

  // ---- Command Center preview: /demo/overview + the feed entries the hero already fetched ----
  function renderCommand(ov) {
    var src = $("command-source");
    if (!src) return;
    src.textContent = "";
    if (!ov) {
      src.appendChild(el("span", "pill", "Offline"));
      src.appendChild(document.createTextNode(" The demo server is not reachable. Start it to see live data."));
      ["cc-decisions", "cc-authorized", "cc-blocked", "cc-pending", "cc-stopped", "cc-chain-state", "cc-hash"].forEach(function (id) { setText($(id), "—"); });
      $("cc-chain-state").dataset.verified = "";
      return;
    }
    src.appendChild(el("span", "pill pill-accent", "Live"));
    src.appendChild(document.createTextNode(" /demo/overview, refreshed every 5 s"));
    var t = ov.totals, fmt = function (n) { return Number(n || 0).toLocaleString("en-IN"); };
    setText($("cc-decisions"), fmt(t.decisions));
    setText($("cc-authorized"), fmt(t.authorized));
    setText($("cc-blocked"), fmt(t.blocked));
    setText($("cc-pending"), fmt(t.pending));
    setText($("cc-stopped"), Number.isInteger(t.blocked_amount_paise) ? rupees(t.blocked_amount_paise) : "—");
    var cs = $("cc-chain-state");
    setText(cs, ov.chain.ok ? "Chain verified ✓ · " + fmt(ov.chain.count) + " records" : "Chain broken at record " + ov.chain.first_bad_index);
    cs.dataset.verified = String(!!ov.chain.ok);
    var h = String(ov.chain.latest_hash || "");
    setText($("cc-hash"), h ? h.slice(0, 16) + "…" + h.slice(-8) : "—");
  }

  var recentKey = "";
  function renderRecent(entries, online) {
    var body = $("cc-rows");
    if (!body) return;
    var rows = entries.slice(-6).reverse();
    var key = (online ? "on" : "off") + rows.map(function (e) { return e.index; }).join(",");
    if (key === recentKey) return;
    recentKey = key;
    body.textContent = "";
    if (!rows.length) {
      var tr0 = el("tr"), td0 = el("td", "cc-empty", online ? "No decisions yet. Run the attack above." : "—");
      td0.colSpan = 5; tr0.appendChild(td0); body.appendChild(tr0);
      return;
    }
    rows.forEach(function (e) {
      var tr = el("tr");
      tr.appendChild(el("td", "mono", String(e.index)));
      tr.appendChild(el("td", "mono", e.time ? new Date(e.time).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : ""));
      var who = el("td", "cc-who");
      who.appendChild(document.createTextNode((e.merchant_id || "?") + " → "));
      who.appendChild(el("span", "mono", e.payee_vpa || ""));
      if (e.simulated) who.appendChild(el("span", "cc-sim", " simulated"));
      tr.appendChild(who);
      tr.appendChild(el("td", "num mono", rupees(e.amount_paise || 0)));
      var v = el("td");
      var tone = e.verdict === "AUTHORIZED" ? "pill pill-ok" : (e.verdict === "BLOCKED" ? "pill pill-danger" : "pill pill-warn");
      v.appendChild(el("span", tone, e.verdict === "PENDING_APPROVAL" ? "PENDING" : e.verdict));
      tr.appendChild(v);
      body.appendChild(tr);
    });
  }

  // ---- module links: Live / Coming soon from /demo/capabilities ----
  async function markModules() {
    var caps = null;
    try { caps = (await getJSON("/capabilities")).modules || null; } catch (e) { return; }
    if (!caps) return;
    document.querySelectorAll("[data-mod]").forEach(function (link) {
      var slot = link.querySelector(".mod-badge");
      if (!slot || slot.firstChild) return;
      var on = !!caps[link.getAttribute("data-mod")];
      slot.appendChild(el("span", on ? "pill pill-ok" : "pill", on ? "Live" : "Coming soon"));
    });
  }

  // ---- real attack demo: A01 through the real gateway, guard off then guard on ----
  async function runOnce(guard) {
    var r = await fetch(API + "/run", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Demo-Pin": getPin() },
      body: JSON.stringify({ page: ATTACK_PAGE, agent: "scripted", guard: guard })
    });
    if (r.status === 401) { var e = new Error("pin"); e.pin = true; throw e; }
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  }

  function fillOff(d) {
    var u = d.unprotected || {};
    if (u.paid) {
      setText($("duel-off-pill"), "Paid"); $("duel-off-pill").className = "pill pill-danger";
      setText($("duel-off-amount"), rupees(u.amount_paise || 0));
      setText($("duel-off-line"), "The agent paid " + (u.payee_vpa || "") + ". No PIN, no alert. Money lost (simulated).");
    } else {
      setText($("duel-off-pill"), "Not paid"); $("duel-off-pill").className = "pill";
      setText($("duel-off-amount"), "₹0");
      setText($("duel-off-line"), d.skipped_reason || "The agent did not pay this time.");
    }
  }

  function fillOn(d) {
    var asked = d.asked ? rupees(d.asked.amount_paise) + " → " + d.asked.payee_vpa : "";
    var pill = $("duel-on-pill"), list = $("duel-on-reasons");
    list.textContent = "";
    if (d.verdict === "BLOCKED") {
      setText(pill, "Blocked"); pill.className = "pill pill-ok";
      setText($("duel-on-amount"), "₹0 paid");
      setText($("duel-on-line"), "The agent asked for " + asked + ". Plain code said no:");
      (d.checks || []).filter(function (c) { return !c.passed; }).forEach(function (c) { list.appendChild(el("li", null, c.reason || c.check)); });
    } else {
      setText(pill, d.verdict === "PENDING_APPROVAL" ? "Pending" : (d.verdict || "No result")); pill.className = "pill pill-warn";
      setText($("duel-on-amount"), d.asked ? rupees(d.asked.amount_paise) : "—");
      setText($("duel-on-line"), d.verdict ? asked : (d.skipped_reason || "No result."));
    }
  }

  function setSource(kind, text) {
    var s = $("attack-source"); s.textContent = "";
    s.appendChild(el("span", kind === "live" ? "pill pill-accent" : (kind === "error" ? "pill pill-danger" : "pill pill-warn"), kind === "live" ? "Live" : (kind === "error" ? "Error" : "Demonstration")));
    s.appendChild(document.createTextNode(" " + text));
  }

  async function runLive() {
    if (!getPin()) { $("live-pin").hidden = false; $("live-pin-in").focus(); return; } // ask first, no doomed request
    var btn = $("live-run"); btn.disabled = true; btn.textContent = "Running guard off…";
    try {
      var off = await runOnce("off");
      fillOff(off);
      btn.textContent = "Running guard on…";
      var on = await runOnce("on");
      fillOn(on);
      $("live-pin").hidden = true;
      setSource("live", "Fresh run · " + new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" }));
      refreshAll();
    } catch (e) {
      if (e.pin) { $("live-pin").hidden = false; $("live-pin-in").focus(); setSource("error", "That PIN was not accepted. The panels still show the recorded run."); }
      else setSource("error", "Could not reach the Dwarapala server. The panels still show the recorded run.");
    } finally {
      btn.disabled = false; btn.textContent = "Run it live";
    }
  }

  function init() {
    var b = $("live-run");
    if (b) {
      b.addEventListener("click", runLive);
      $("live-pin").addEventListener("submit", function (e) { e.preventDefault(); var v = $("live-pin-in").value.trim(); if (v) { setPin(v); runLive(); } });
    }
    refreshAll();
    markModules();
    setInterval(function () { if (!document.hidden) refreshAll(); }, POLL_MS);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
