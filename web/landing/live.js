/* Dwarapala landing page: live hooks into the demo backend.
   Same origin as the app (/app/), so the API is "../demo/...". All API text goes in with textContent. */
(function () {
  "use strict";
  var API = "../demo";
  var PIN_KEY = "dwarapala_demo_pin"; // shared with the app (sessionStorage)
  var ATTACK_PAGE = "megadeals_attack_8000.html";

  function $(id) { return document.getElementById(id); }
  function getPin() { try { return sessionStorage.getItem(PIN_KEY) || ""; } catch (e) { return ""; } }
  function setPin(v) { try { sessionStorage.setItem(PIN_KEY, v); } catch (e) {} }
  function rupees(paise) { return "₹" + (paise / 100).toLocaleString("en-IN", { maximumFractionDigits: 2 }); }
  function guardOn() { var t = document.querySelector(".tg"); return !t || t.getAttribute("aria-checked") !== "false"; }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }

  async function getJSON(path) {
    var r = await fetch(API + path, { headers: { Accept: "application/json" } });
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  }

  // ---- live stats -------------------------------------------------------
  var statsRequest = 0;
  async function refreshStats() {
    var requestId = ++statsRequest;
    var [scoreboard, blackbox] = await Promise.allSettled([getJSON("/scoreboard"), getJSON("/blackbox")]);
    if (requestId !== statsRequest) return;

    var sb = scoreboard.value;
    $("proof-blocked").textContent = sb ? sb.attacks_blocked.toLocaleString("en-IN") : "—";
    $("proof-saved").textContent = sb && Number.isInteger(sb.blocked_attack_amount_paise)
      ? rupees(sb.blocked_attack_amount_paise) : "—";

    var bb = blackbox.value;
    $("proof-decisions").textContent = bb ? bb.count.toLocaleString("en-IN") : "—";
    var chain = $("proof-chain");
    var status = bb ? (bb.ok ? "Audit log chain verified ✓" : "Audit log chain broken ✗") : "Audit log unavailable";
    if (chain.textContent !== status) chain.textContent = status;
    chain.dataset.verified = bb ? String(bb.ok) : "";
  }

  // ---- module cards: live / coming soon --------------------------------
  async function markModules() {
    var caps = null;
    try { caps = (await getJSON("/capabilities")).modules || null; } catch (e) { return; }
    if (!caps) return;
    document.querySelectorAll(".mcard[data-mod]").forEach(function (card) {
      var on = !!caps[card.getAttribute("data-mod")];
      var top = card.querySelector(".mtop b");
      if (!top || card.querySelector(".mlive")) return;
      top.appendChild(el("span", "mlive" + (on ? " on" : ""), on ? "Live" : "Coming soon"));
    });
  }

  // ---- run the vault attack live ---------------------------------------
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
      (d.checks || []).filter(function (c) { return !c.passed; }).slice(0, 5).forEach(function (c) { ul.appendChild(el("li", null, c.reason)); });
      out.appendChild(ul);
    } else if (d.verdict) {
      out.appendChild(el("span", "v ok", d.verdict));
      out.appendChild(el("div", null, asked));
    } else {
      out.appendChild(el("div", null, d.skipped_reason || "No result."));
    }
  }

  async function runLive() {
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
      refreshStats();
    } catch (e) {
      var out = $("live-out"); out.hidden = false; out.textContent = "Could not reach the Dwarapala server. Start it, then try again.";
    } finally {
      btn.disabled = false; label();
    }
  }

  function label() { var b = $("live-run"); if (b) b.textContent = guardOn() ? "Run this attack live (guard on)" : "Run this attack live (guard off)"; }

  function init() {
    var b = $("live-run"); if (!b) return;
    b.addEventListener("click", runLive);
    $("live-pin").addEventListener("submit", function (e) { e.preventDefault(); var v = $("live-pin-in").value.trim(); if (v) { setPin(v); runLive(); } });
    document.querySelectorAll(".tg").forEach(function (t) { t.addEventListener("click", function () { setTimeout(label, 0); }); });
    label(); refreshStats(); markModules();
    setInterval(function () { if (!document.hidden) refreshStats(); }, 5000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
