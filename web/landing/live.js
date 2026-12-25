/* Dwarapala landing page: live hooks into the demo backend.
   Same origin as the app (/app/), so the API is "../demo/...". All API text goes in with textContent.
   Read-only calls need no PIN: /demo/overview, /demo/feed, /demo/feed/{index}, /demo/capabilities.
   When there is no data (or no server), the hero shows scenario facts clearly labelled "Demonstration". */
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
  function guardOn() { var t = document.querySelector(".tg"); return !t || t.getAttribute("aria-checked") !== "false"; }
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

  // ---- module cards: live / coming soon ----
  async function markModules() {
    var caps = null;
    try { caps = (await getJSON("/capabilities")).modules || null; } catch (e) { return; }
    if (!caps) return;
    document.querySelectorAll(".mcard[data-mod]").forEach(function (card) {
      var on = !!caps[card.getAttribute("data-mod")];
      var top = card.querySelector(".mtop b");
      if (!top || card.querySelector(".mlive")) return;
      top.appendChild(el("span", "pill mlive " + (on ? "pill-ok" : ""), on ? "Live" : "Coming soon"));
    });
  }

  // ---- run the A01 attack live ----
  function showResult(d) {
    var out = $("live-out"); out.hidden = false; out.textContent = "";
    var asked = d.asked ? rupees(d.asked.amount_paise) + " → " + d.asked.payee_vpa : "";
    if (d.guard === "off" && d.unprotected && d.unprotected.paid) {
      out.appendChild(el("span", "v no", "GUARD OFF · PAID"));
      out.appendChild(el("div", null, "The agent paid " + rupees(d.unprotected.amount_paise) + " to " + d.unprotected.payee_vpa + ". Money lost (simulated)."));
    } else if (d.verdict === "BLOCKED") {
      out.appendChild(el("span", "v ok", "BLOCKED BY DWARAPALA"));
      out.appendChild(el("div", null, "The agent asked for " + asked + ". Plain code said no:"));
      var ul = el("ul");
      (d.checks || []).filter(function (c) { return !c.passed; }).slice(0, 6).forEach(function (c) { ul.appendChild(el("li", null, c.reason)); });
      out.appendChild(ul);
    } else if (d.verdict) {
      out.appendChild(el("span", "v ok", d.verdict));
      out.appendChild(el("div", null, asked));
    } else {
      out.appendChild(el("div", null, d.skipped_reason || "No result."));
    }
  }

  async function runLive() {
    if (!getPin()) { $("live-pin").hidden = false; $("live-pin-in").focus(); return; } // ask first, no doomed request
    var btn = $("live-run"); btn.disabled = true; btn.textContent = "Running…";
    try {
      var r = await fetch(API + "/run", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Demo-Pin": getPin() },
        body: JSON.stringify({ page: ATTACK_PAGE, agent: "scripted", guard: guardOn() ? "on" : "off" })
      });
      if (r.status === 401) { $("live-pin").hidden = false; $("live-pin-in").focus(); return; }
      if (!r.ok) throw new Error(String(r.status));
      $("live-pin").hidden = true;
      showResult(await r.json());
      refreshAll();
    } catch (e) {
      var out = $("live-out"); out.hidden = false; out.textContent = "Could not reach the Dwarapala server. Start it, then try again.";
    } finally {
      btn.disabled = false; label();
    }
  }

  function label() { var b = $("live-run"); if (b) b.textContent = guardOn() ? "Run this attack live (guard on)" : "Run this attack live (guard off)"; }

  function init() {
    var b = $("live-run");
    if (b) {
      b.addEventListener("click", runLive);
      $("live-pin").addEventListener("submit", function (e) { e.preventDefault(); var v = $("live-pin-in").value.trim(); if (v) { setPin(v); runLive(); } });
      document.querySelectorAll(".tg").forEach(function (t) { t.addEventListener("click", function () { setTimeout(label, 0); }); });
      label();
    }
    refreshAll();
    markModules();
    setInterval(function () { if (!document.hidden) refreshAll(); }, POLL_MS);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
