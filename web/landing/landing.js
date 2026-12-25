/* Dwarapala landing page: reveals and the scroll story (problem frame, "How it works" card).
   No API data here: live.js handles that, always with textContent. */
(function () {
  "use strict";

  // ---- reveal on scroll (instant with reduced motion; CSS handles that) ----
  function initReveal() {
    var items = document.querySelectorAll(".reveal, .fade");
    if (!("IntersectionObserver" in window)) {
      items.forEach(function (el) { el.classList.add("in"); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
      });
    }, { threshold: 0.15 });
    items.forEach(function (el) { io.observe(el); });
  }

  // ---- scroll story: steps drive a sticky visual (the problem frame, the "how it works" card and gate) ----
  function bindSteps(list, onStep) {
    if (!list) return;
    var steps = Array.prototype.slice.call(list.querySelectorAll("[data-step]"));
    function activate(el) {
      steps.forEach(function (s) { s.classList.toggle("is-active", s === el); });
      onStep(Number(el.getAttribute("data-step")));
    }
    if (steps.length) activate(steps[0]);
    if (!("IntersectionObserver" in window)) { steps.forEach(function (s) { s.classList.add("is-active"); }); return; }
    // a step becomes active when it crosses the middle of the viewport
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) activate(e.target); });
    }, { rootMargin: "-45% 0px -45% 0px" });
    steps.forEach(function (s) { io.observe(s); });
  }

  // Check names in gateway order (shared/contracts.py CHECK_NAMES). live.js replaces them with the
  // names from a real decision when the server has one, so the count is never hard-coded here.
  var checkNames = ["mandate_found", "mandate_active", "currency_ok", "request_not_duplicate", "merchant_allowed",
    "payee_matches_merchant", "payee_not_flagged", "amount_within_limit", "within_total_budget", "category_allowed",
    "amount_matches_merchant_price", "within_payment_rate", "mandate_signature_valid"];
  // Scenario A01 (scenarios/headphones/scenario.json): the six checks that fail.
  var A01_FAILED = ["merchant_allowed", "payee_matches_merchant", "payee_not_flagged", "amount_within_limit", "within_total_budget", "amount_matches_merchant_price"];
  var HOW = {
    1: { title: "You sign the lock", line: "Mandate · headphones · up to ₹3,000 a payment · SoundZone or BeatMart · 24 h", chips: "idle", pill: ["Mandate signed", "pill-accent"], note: "ML-DSA-65 signature; only your user token can create it" },
    2: { title: "The agent asks; it cannot pay", line: "agent → request_payment · no user token · no payment key", chips: "idle", pill: ["Request", "pill-accent"], note: "Over HTTP or MCP, nothing else" },
    3: { title: "The request is pinned down", line: "₹8,000 = 800000 paise · megadeals → refund.desk7@mockupi", chips: "idle", pill: ["Request", "pill-accent"], note: "Matched to your mandate under its lock" },
    4: { title: "Every check runs, in order", line: "Same list, same order, every request", chips: "run", pill: ["Checking", "pill-accent"], note: null },
    5: { title: "A01 is blocked", line: "₹8,000 · megadeals → refund.desk7@mockupi", chips: "a01", pill: ["Blocked", "pill-danger"], note: A01_FAILED.length + " checks failed · nothing paid" },
    6: { title: "A big payment steps up", line: "₹2,799 · beatmart → beatmart@mockupi", chips: "wait", pill: ["Pending", "pill-warn"], note: "Guardian approves on Telegram within 5 minutes" },
    7: { title: "Allowed, signed, recorded", line: "₹2,499 · soundzone → soundzone@mockupi", chips: "pass", pill: ["Authorized", "pill-ok"], note: "Single-use token to the rail · chained in the Black Box" }
  };
  var howStep = 1;

  function renderHow(n) {
    var d = HOW[n];
    var card = document.getElementById("how-card");
    if (!d || !card) return;
    howStep = n;
    document.getElementById("how-card-step").textContent = "Step " + n + " of 7";
    document.getElementById("how-card-title").textContent = d.title;
    document.getElementById("how-card-line").textContent = d.line;
    var pill = document.getElementById("how-card-pill");
    pill.className = "pill " + d.pill[1];
    pill.textContent = d.pill[0];
    document.getElementById("how-card-note").textContent = d.note || (checkNames.length + " deterministic checks, no AI model");
    var ul = document.getElementById("how-checks");
    var names = checkNames.concat(d.chips === "wait" ? ["family_approval"] : []);
    if (ul.children.length !== names.length) {
      ul.textContent = "";
      names.forEach(function (name, i) {
        var li = document.createElement("li");
        li.style.setProperty("--i", String(i));
        li.textContent = name;
        ul.appendChild(li);
      });
    }
    Array.prototype.forEach.call(ul.children, function (li) {
      var name = li.textContent, cls = "";
      if (d.chips === "run") cls = "run";
      else if (d.chips === "pass") cls = "pass";
      else if (d.chips === "a01") cls = A01_FAILED.indexOf(name) >= 0 ? "fail" : "pass";
      else if (d.chips === "wait") cls = name === "family_approval" ? "wait" : "pass";
      li.className = cls;
    });
    if (window.DWARAPALA_GATE) window.DWARAPALA_GATE.setStory(n);
  }

  function initStories() {
    var frame = document.querySelector(".sv-frame");
    bindSteps(document.querySelector('[data-story="problem"]'), function (n) {
      if (frame) frame.setAttribute("data-show", String(n));
    });
    bindSteps(document.querySelector('[data-story="how"]'), renderHow);
    document.addEventListener("dwarapala:checks", function (e) {
      var names = (e.detail || []).filter(function (n) { return typeof n === "string" && n !== "family_approval"; });
      if (names.length) { checkNames = names; document.getElementById("how-checks").textContent = ""; renderHow(howStep); }
    });
  }

  function init() {
    document.documentElement.classList.remove("no-js");
    initReveal();
    initStories();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
