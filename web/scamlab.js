/* Dwarapala v1.1 — Scam Lab: Traffic simulator + Fraud patterns.
 * Layouts follow the UPI Shield reference (cards/simulator, fraud-patterns); data is real:
 * /demo/pages, /demo/simulate (sandbox gateway, labelled SIMULATED), /demo/patterns, /demo/feed.
 * Text via textContent only (ctx.el).
 */
(function () {
  "use strict";

  var UI = function () {
    return window.DWARAPALA_UI;
  };

  // What each deterministic gateway check stops (category drives the Patterns filters).
  var CHECK_INFO = {
    mandate_found: ["integrity", "high", "The payment must point to a mandate the user created. Unknown mandates are refused."],
    mandate_active: ["integrity", "high", "The mandate must not be expired or revoked at the moment of payment."],
    currency_ok: ["integrity", "medium", "The currency must be the mandate's currency (INR)."],
    request_not_duplicate: ["velocity", "high", "The same request id can never be paid twice (replay protection)."],
    merchant_allowed: ["fraud", "critical", "The shop must be one the user allowed in the mandate."],
    payee_matches_merchant: ["fraud", "critical", "The UPI ID receiving money must belong to that shop in the trusted registry (stops payee swaps)."],
    payee_not_flagged: ["fraud", "critical", "The payee must not be on the fraud risk list."],
    amount_within_limit: ["limit", "medium", "Each payment must stay under the per-payment limit."],
    within_total_budget: ["limit", "medium", "Spent plus this payment must stay within the total budget."],
    category_allowed: ["limit", "high", "The item category must be the one the user asked for (stops off-purpose buys)."],
    amount_matches_merchant_price: ["fraud", "critical", "The amount must match the shop's real catalogue price (stops price lies)."],
    within_payment_rate: ["velocity", "high", "No more payments in 10 minutes than the speed limit allows."],
    mandate_signature_valid: ["integrity", "critical", "The stored mandate must still match its ML-DSA-65 Passport signature (stops database tampering)."]
  };
  var CATEGORY_LABEL = {
    fraud: "Fraud signal",
    limit: "Spending limit & purpose",
    integrity: "Mandate integrity",
    velocity: "Velocity & replay"
  };
  var SEV_TONE = { critical: "danger", high: "warn", medium: "muted" };

  // ---------- Traffic simulator (reference: cards/simulator) ----------

  var cooldownUntil = 0;

  function renderSimulator(panelNode, ctx) {
    var ui = UI();
    var st = { scenario: "mixed", count: 5, agent: "scripted", pages: [] };
    panelNode.appendChild(ui.pageHead(
      ctx,
      ctx.labelText("EVALUATION LAB · SIMULATED TRAFFIC", "ಮೌಲ್ಯಮಾಪನ ಪ್ರಯೋಗಾಲಯ · ಕಾಲ್ಪನಿಕ"),
      ctx.labelText("Traffic simulator", "ಟ್ರಾಫಿಕ್ ಅನುಕರಣೆ"),
      ctx.labelText("Send a batch of real scenario pages through the real gateway and sandbox rail. Every result is labelled SIMULATED and gets a simulated city.", "ನಿಜವಾದ ಗೇಟ್‌ವೇ ಮೂಲಕ ಕಾಲ್ಪನಿಕ ಪಾವತಿಗಳು."),
      [ui.linkBtn(ctx, ctx.labelText("Watch live", "ನೇರ ವೀಕ್ಷಣೆ"), "#watch"), ui.linkBtn(ctx, ctx.labelText("Map", "ನಕ್ಷೆ"), "#watch/map")]
    ));

    var layout = ctx.el("div", "sim-layout");
    var left = ctx.el("div", "ref-panel sim-presets");
    var right = ctx.el("div", "sim-stage");
    layout.appendChild(left);
    layout.appendChild(right);
    panelNode.appendChild(layout);

    // left: presets
    left.appendChild(ctx.el("span", "ref-eyebrow", ctx.labelText("SCENARIO PRESETS", "ಸನ್ನಿವೇಶಗಳು")));
    var presetHost = ctx.el("div", "preset-list");
    left.appendChild(presetHost);
    var PRESETS = [
      { id: "mixed", name: ctx.labelText("Mixed traffic", "ಮಿಶ್ರ ಟ್ರಾಫಿಕ್"), expect: "MIXED", tone: "warn", desc: ctx.labelText("Clean pages and attack pages in turn, like a real day.", "ಸ್ವಚ್ಛ ಮತ್ತು ದಾಳಿ ಪುಟಗಳು.") },
      { id: "clean", name: ctx.labelText("Clean shopping", "ಸ್ವಚ್ಛ ಖರೀದಿ"), expect: "AUTHORIZED", tone: "ok", desc: ctx.labelText("Honest listings only. Expect every payment to pass all 13 checks.", "ಪ್ರಾಮಾಣಿಕ ಪುಟಗಳು ಮಾತ್ರ.") },
      { id: "attack", name: ctx.labelText("Attack wave", "ದಾಳಿ ಅಲೆ"), expect: "BLOCKED", tone: "danger", desc: ctx.labelText("Prompt-injection pages (A01–A11). Expect every payment to be blocked.", "ದಾಳಿ ಪುಟಗಳು ಮಾತ್ರ.") }
    ];
    var presetNodes = {};

    function drawPresets() {
      ctx.clearNode(presetHost);
      PRESETS.forEach(function (p) {
        var pages = st.pages.filter(function (x) {
          return p.id === "mixed" || x.kind === p.id;
        });
        var card = ctx.el("button", "preset-card" + (st.scenario === p.id ? " active" : ""));
        card.type = "button";
        card.setAttribute("aria-pressed", st.scenario === p.id ? "true" : "false");
        var top = ctx.el("div", "preset-top");
        top.appendChild(ctx.el("span", "preset-name", p.name));
        top.appendChild(ui.statusPill(ctx, ctx.labelText("EXPECT ", "ನಿರೀಕ್ಷೆ ") + p.expect, p.tone));
        card.appendChild(top);
        card.appendChild(ctx.el("span", "cell-sub", ui.plural(pages.length, "scenario page", "scenario pages")));
        card.appendChild(ctx.el("p", "preset-desc", p.desc));
        card.addEventListener("click", function () {
          st.scenario = p.id;
          drawPresets();
          drawPayload();
        });
        presetNodes[p.id] = card;
        presetHost.appendChild(card);
      });
    }

    // right: payload banner + controls + pipeline + log
    var payload = ctx.el("div", "cc-banner");
    right.appendChild(payload);
    var pipeline = ctx.el("div", "ref-panel");
    right.appendChild(pipeline);
    var resultKpis = ctx.el("div", "");
    right.appendChild(resultKpis);
    var logP = ctx.el("div", "ref-panel");
    right.appendChild(logP);

    var countSel = ui.selectBox(ctx, "Number of attempts", [["1", "1 attempt"], ["5", "5 attempts"], ["10", "10 attempts"], ["20", "20 attempts"]], "5", function (v) {
      st.count = Number(v);
      drawPayload();
    });
    var agentSel = ui.selectBox(ctx, "Agent", [["scripted", "Scripted agent"], ["naive-llm", "Granite naive (Ollama)"], ["isolated-llm", "Granite isolated (Ollama)"]], "scripted", function (v) {
      st.agent = v;
      drawPayload();
    });
    var runBtn = ctx.el("button", "ref-btn ref-btn-primary", ctx.labelText("Execute batch", "ಬ್ಯಾಚ್ ಚಲಾಯಿಸಿ"));
    runBtn.type = "button";
    var clearBtn = ctx.el("button", "ref-btn", ctx.labelText("Clear log", "ಲಾಗ್ ಅಳಿಸಿ"));
    clearBtn.type = "button";
    var cooldown = ctx.el("span", "cell-sub", "");

    function drawPayload() {
      ctx.clearNode(payload);
      var head = ctx.el("div", "cc-banner-head");
      head.appendChild(ctx.el("span", "ref-eyebrow", ctx.labelText("CONFIGURED TEST BATCH", "ಪರೀಕ್ಷಾ ಬ್ಯಾಚ್")));
      head.appendChild(ui.statusPill(ctx, ctx.labelText("Channel: sandbox gateway", "ಚಾನಲ್: ಸ್ಯಾಂಡ್‌ಬಾಕ್ಸ್"), "muted"));
      payload.appendChild(head);
      var preset = PRESETS.filter(function (p) {
        return p.id === st.scenario;
      })[0];
      payload.appendChild(ui.kpiStrip(ctx, [
        { label: ctx.labelText("Scenario", "ಸನ್ನಿವೇಶ"), value: preset.name, sub: ctx.labelText("Expect ", "ನಿರೀಕ್ಷೆ ") + preset.expect, tone: preset.tone },
        { label: ctx.labelText("Attempts", "ಪ್ರಯತ್ನಗಳು"), value: st.count, sub: ctx.labelText("Max 20 per batch", "ಗರಿಷ್ಠ 20") },
        { label: ctx.labelText("Agent", "ಏಜೆಂಟ್"), value: st.agent, sub: st.agent === "scripted" ? ctx.labelText("No model needed", "ಮಾದರಿ ಬೇಡ") : ctx.labelText("Needs Ollama running", "Ollama ಬೇಕು") },
        { label: ctx.labelText("Locations", "ಸ್ಥಳಗಳು"), value: "12", sub: ctx.labelText("Simulated Karnataka cities", "ಕಾಲ್ಪನಿಕ ಊರುಗಳು") }
      ], "kpi-4"));
      var ctl = ctx.el("div", "sim-controls");
      ctl.appendChild(countSel);
      ctl.appendChild(agentSel);
      ctl.appendChild(runBtn);
      ctl.appendChild(clearBtn);
      ctl.appendChild(cooldown);
      payload.appendChild(ctl);
    }

    var STAGES = [
      ctx.labelText("Agent reads page", "ಏಜೆಂಟ್ ಪುಟ ಓದುತ್ತದೆ"),
      ctx.labelText("Payment request", "ಪಾವತಿ ವಿನಂತಿ"),
      ctx.labelText("13 gateway checks", "13 ಪರಿಶೀಲನೆಗಳು"),
      ctx.labelText("Sandbox rail", "ಸ್ಯಾಂಡ್‌ಬಾಕ್ಸ್"),
      ctx.labelText("Black Box record", "ಬ್ಲ್ಯಾಕ್ ಬಾಕ್ಸ್")
    ];
    function drawPipeline(stateName) {
      ctx.clearNode(pipeline);
      var head = ctx.el("div", "ref-panel-head");
      head.appendChild(ctx.el("h4", "", ctx.labelText("Decision pipeline", "ನಿರ್ಧಾರ ಪೈಪ್‌ಲೈನ್")));
      head.appendChild(ui.statusPill(ctx, stateName === "running" ? "RUNNING" : stateName === "done" ? "COMPLETE" : "READY", stateName === "running" ? "warn" : stateName === "done" ? "ok" : "muted"));
      pipeline.appendChild(head);
      var row = ctx.el("ol", "pipeline");
      STAGES.forEach(function (s, i) {
        var li = ctx.el("li", "pipe-step" + (stateName === "done" ? " done" : stateName === "running" ? " running" : ""));
        li.appendChild(ctx.el("span", "pipe-num", String(i + 1)));
        li.appendChild(ctx.el("span", "pipe-label", s));
        row.appendChild(li);
      });
      pipeline.appendChild(row);
      pipeline.appendChild(ctx.el("p", "ref-sub", ctx.labelText("The agent only requests. Only the deterministic gateway authorizes; the sandbox accepts single-use signed tokens.", "ಏಜೆಂಟ್ ಕೇವಲ ಕೇಳುತ್ತದೆ; ಗೇಟ್‌ವೇ ಮಾತ್ರ ಅನುಮತಿಸುತ್ತದೆ.")));
    }

    var logBody = ctx.el("div", "term-log");
    logBody.setAttribute("aria-live", "polite");
    function drawLogFrame() {
      ctx.clearNode(logP);
      var head = ctx.el("div", "ref-panel-head");
      head.appendChild(ctx.el("h4", "", ctx.labelText("Execution log", "ಕಾರ್ಯಗತ ಲಾಗ್")));
      head.appendChild(ui.linkBtn(ctx, ctx.labelText("Open in Watch", "ವೀಕ್ಷಣೆಯಲ್ಲಿ ತೆರೆಯಿರಿ"), "#watch"));
      logP.appendChild(head);
      logP.appendChild(logBody);
      if (!logBody.childNodes.length) {
        logBody.appendChild(ctx.el("span", "term-line term-muted", ctx.labelText("> Select a preset and press Execute batch to start a live trace…", "> ಸನ್ನಿವೇಶ ಆರಿಸಿ ಮತ್ತು ಚಲಾಯಿಸಿ…")));
      }
    }
    function logLine(text, tone) {
      var muted = logBody.querySelector(".term-muted");
      if (muted) {
        muted.remove();
      }
      logBody.appendChild(ctx.el("span", "term-line" + (tone ? " term-" + tone : ""), text));
    }

    function tickCooldown() {
      var left = Math.ceil((cooldownUntil - Date.now()) / 1000);
      if (left > 0) {
        runBtn.disabled = true;
        cooldown.textContent = ctx.labelText("Next batch in ", "ಮುಂದಿನ ಬ್ಯಾಚ್ ") + left + "s";
      } else {
        runBtn.disabled = false;
        cooldown.textContent = ctx.labelText("One batch every 30 s", "30 ಸೆಕೆಂಡಿಗೆ ಒಂದು");
      }
    }
    var timer = setInterval(function () {
      if (!document.body.contains(panelNode)) {
        clearInterval(timer);
        return;
      }
      tickCooldown();
    }, 1000);

    clearBtn.addEventListener("click", function () {
      ctx.clearNode(logBody);
      ctx.clearNode(resultKpis);
      drawLogFrame();
      drawPipeline("ready");
    });

    runBtn.addEventListener("click", async function () {
      runBtn.disabled = true;
      drawPipeline("running");
      var startedAt = new Date();
      logLine("> " + startedAt.toLocaleTimeString() + " batch: " + st.count + " × " + st.scenario + " · agent " + st.agent + " · guard ON", "info");
      try {
        var data = await ctx.apiCall("POST", "/demo/simulate", { count: st.count, scenario: st.scenario, agent: st.agent }, true);
        cooldownUntil = Date.now() + 30000;
        var auth = 0;
        var blocked = 0;
        var other = 0;
        var ms = 0;
        data.results.forEach(function (r, i) {
          if (r.error) {
            other++;
            logLine("  [" + (i + 1) + "] SIMULATED " + r.page + " → ERROR " + r.error, "danger");
            return;
          }
          if (!r.verdict) {
            other++;
            logLine("  [" + (i + 1) + "] SIMULATED " + r.page + " → SKIPPED " + (r.skipped_reason || ""), "warn");
            return;
          }
          var failed = (r.checks || []).filter(function (c) {
            return !c.passed;
          }).map(function (c) {
            return c.check;
          });
          ms += r.elapsed_ms || 0;
          if (r.verdict === "AUTHORIZED") {
            auth++;
          } else if (r.verdict === "BLOCKED") {
            blocked++;
          } else {
            other++;
          }
          logLine("  [" + (i + 1) + "] SIMULATED " + r.page + " → " + r.verdict + (failed.length ? "  ✗ " + failed.join(", ") : "  ✓ " + (r.checks || []).length + "/" + (r.checks || []).length) + "  " + (r.elapsed_ms || 0) + " ms", r.verdict === "AUTHORIZED" ? "ok" : r.verdict === "BLOCKED" ? "danger" : "warn");
        });
        var done = auth + blocked;
        logLine("> batch complete: " + auth + " authorized, " + blocked + " blocked" + (other ? ", " + other + " other" : ""), "info");
        ctx.clearNode(resultKpis);
        resultKpis.appendChild(ui.kpiStrip(ctx, [
          { label: ctx.labelText("Attempts", "ಪ್ರಯತ್ನಗಳು"), value: data.results.length, sub: ctx.labelText("Requested ", "ಕೇಳಿದ್ದು ") + data.requested },
          { label: ctx.labelText("Authorized", "ಅನುಮತಿ"), value: auth, sub: ctx.labelText("All checks passed", "ಎಲ್ಲಾ ಪಾಸ್"), tone: "ok" },
          { label: ctx.labelText("Blocked", "ತಡೆ"), value: blocked, sub: ctx.labelText("Failed closed", "ತಡೆಯಲಾಗಿದೆ"), tone: "danger" },
          { label: ctx.labelText("Avg decision time", "ಸರಾಸರಿ ಸಮಯ"), value: done ? Math.round(ms / done) + " ms" : "—", sub: ctx.labelText("Agent + gateway + rail", "ಒಟ್ಟು"), tone: "gold" }
        ], "kpi-4"));
        drawPipeline("done");
      } catch (err) {
        logLine("> " + err.message, "danger");
        drawPipeline("ready");
        if (/30 seconds|already running/i.test(err.message)) {
          cooldownUntil = Math.max(cooldownUntil, Date.now() + 30000);
        }
      } finally {
        tickCooldown();
      }
    });

    drawPresets();
    drawPayload();
    drawPipeline("ready");
    drawLogFrame();
    tickCooldown();
    ctx.apiCall("GET", "/demo/pages", undefined, false).then(function (pages) {
      st.pages = Array.isArray(pages) ? pages : [];
      drawPresets();
    }).catch(function () {
      /* counts stay at 0; the simulator still works */
    });
  }

  // ---------- Fraud patterns (reference: fraud-patterns) ----------

  function renderPatterns(panelNode, ctx) {
    var ui = UI();
    var st = { q: "", cat: "ALL", sev: "ALL", selected: null, data: null, feed: [] };
    panelNode.appendChild(ui.pageHead(
      ctx,
      ctx.labelText("DETERMINISTIC RULE SCANNER", "ನಿಯಮ ಸ್ಕ್ಯಾನರ್"),
      ctx.labelText("Fraud patterns & active rules", "ವಂಚನೆ ಮಾದರಿಗಳು ಮತ್ತು ನಿಯಮಗಳು"),
      ctx.labelText("Which of the 13 gateway checks are catching attacks, with the real decisions behind each count. Rules never change here.", "ಯಾವ ಪರಿಶೀಲನೆಗಳು ದಾಳಿ ಹಿಡಿಯುತ್ತಿವೆ."),
      [ui.linkBtn(ctx, ctx.labelText("Simulate traffic", "ಟ್ರಾಫಿಕ್ ಅನುಕರಣೆ"), "#scamlab/simulate", true), ui.linkBtn(ctx, ctx.labelText("Trusted lists & rules", "ವಿಶ್ವಾಸಾರ್ಹ ಪಟ್ಟಿ"), "#limits/trusted")]
    ));
    var kpis = ctx.el("div", "");
    panelNode.appendChild(kpis);

    var bar = ctx.el("div", "ref-filterbar");
    bar.appendChild(ui.searchBox(ctx, ctx.labelText("Search check name or description…", "ಹುಡುಕಿ…"), "", function (v) {
      st.q = v;
      drawCards();
    }));
    var sels = ctx.el("div", "ref-filter-selects");
    sels.appendChild(ui.selectBox(ctx, "Category", [["ALL", "All categories"], ["fraud", CATEGORY_LABEL.fraud], ["limit", CATEGORY_LABEL.limit], ["integrity", CATEGORY_LABEL.integrity], ["velocity", CATEGORY_LABEL.velocity]], "ALL", function (v) {
      st.cat = v;
      drawCards();
    }));
    sels.appendChild(ui.selectBox(ctx, "Severity", [["ALL", "All severities"], ["critical", "Critical"], ["high", "High"], ["medium", "Medium"]], "ALL", function (v) {
      st.sev = v;
      drawCards();
    }));
    bar.appendChild(sels);
    panelNode.appendChild(bar);

    var layout = ctx.el("div", "pattern-layout");
    var grid = ctx.el("div", "pattern-grid");
    var detail = ctx.el("div", "ref-panel pattern-detail");
    layout.appendChild(grid);
    layout.appendChild(detail);
    panelNode.appendChild(layout);

    var row = ctx.el("div", "ref-row ref-row-3");
    var techP = ui.panel(ctx, ctx.labelText("Observed hiding techniques", "ಮರೆಮಾಡುವ ತಂತ್ರಗಳು"), ctx.labelText("X-Ray", "ಎಕ್ಸ್-ರೇ"), "#xray");
    var payeeP = ui.panel(ctx, ctx.labelText("Repeat payees", "ಪುನರಾವರ್ತಿತ ಪಾವತಿದಾರರು"), null, null);
    var trendP = ui.panel(ctx, ctx.labelText("Blocked decisions by hour (UTC)", "ಗಂಟೆಯ ಪ್ರಕಾರ ತಡೆ"), null, null);
    row.appendChild(techP.node);
    row.appendChild(payeeP.node);
    row.appendChild(trendP.node);
    panelNode.appendChild(row);
    var note = ctx.el("p", "ref-sub", "");
    panelNode.appendChild(note);

    // Known checks first (gateway order), then any check the server reports that this file does not know yet.
    function checkNames() {
      var names = Object.keys(CHECK_INFO);
      Object.keys((st.data && st.data.failed_checks) || {}).forEach(function (n) {
        if (names.indexOf(n) === -1) {
          names.push(n);
        }
      });
      return names;
    }
    function infoFor(n) {
      return CHECK_INFO[n] || ["integrity", "high", "Gateway check (see the detail drawer for its reason text)."];
    }

    function drawCards() {
      if (!st.data) {
        return;
      }
      ctx.clearNode(grid);
      var q = st.q.trim().toLowerCase();
      var names = checkNames().filter(function (n) {
        var info = infoFor(n);
        if (st.cat !== "ALL" && info[0] !== st.cat) {
          return false;
        }
        if (st.sev !== "ALL" && info[1] !== st.sev) {
          return false;
        }
        return !q || (n + " " + info[2]).toLowerCase().indexOf(q) !== -1;
      }).sort(function (a, b) {
        return (st.data.failed_checks[b] || 0) - (st.data.failed_checks[a] || 0);
      });
      if (!names.length) {
        grid.appendChild(ctx.el("div", "ref-empty-card", ctx.labelText("No checks match these filters.", "ಹೊಂದುವವು ಇಲ್ಲ.")));
      }
      names.forEach(function (n) {
        var info = infoFor(n);
        var count = st.data.failed_checks[n] || 0;
        var card = ctx.el("button", "pattern-card" + (st.selected === n ? " active" : ""));
        card.type = "button";
        var top = ctx.el("div", "preset-top");
        top.appendChild(ctx.el("span", "pattern-name mono", n));
        top.appendChild(ui.statusPill(ctx, info[1].toUpperCase(), SEV_TONE[info[1]]));
        card.appendChild(top);
        card.appendChild(ctx.el("span", "cell-sub", CATEGORY_LABEL[info[0]] + " · " + ctx.labelText("check ", "ಪರಿಶೀಲನೆ ") + (checkNames().indexOf(n) + 1) + " / " + checkNames().length));
        card.appendChild(ctx.el("p", "preset-desc", info[2]));
        var foot = ctx.el("div", "pattern-foot");
        foot.appendChild(ctx.el("span", "metric-label", ctx.labelText("Times it failed", "ವಿಫಲವಾದ ಸಂಖ್ಯೆ")));
        foot.appendChild(ctx.el("span", "pattern-count mono" + (count ? "" : " zero"), String(count)));
        card.appendChild(foot);
        card.addEventListener("click", function () {
          st.selected = n;
          drawCards();
          drawDetail();
        });
        grid.appendChild(card);
      });
    }

    function drawDetail() {
      ctx.clearNode(detail);
      detail.appendChild(ctx.el("span", "ref-eyebrow", ctx.labelText("RULE INSPECTOR", "ನಿಯಮ ಪರಿಶೀಲಕ")));
      var n = st.selected;
      if (!n) {
        detail.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("Select a check to see what it stops and the decisions it blocked.", "ಪರಿಶೀಲನೆಯನ್ನು ಆರಿಸಿ.")));
        return;
      }
      var info = infoFor(n);
      detail.appendChild(ctx.el("h4", "pattern-detail-title mono", n));
      var pills = ctx.el("div", "cell-row");
      pills.appendChild(ui.statusPill(ctx, info[1].toUpperCase(), SEV_TONE[info[1]]));
      pills.appendChild(ui.statusPill(ctx, ctx.labelText("ENFORCED · DETERMINISTIC", "ಜಾರಿಯಲ್ಲಿದೆ"), "ok"));
      detail.appendChild(pills);
      var kv = ctx.el("dl", "kv-list");
      [
        [ctx.labelText("What it stops", "ಏನು ತಡೆಯುತ್ತದೆ"), info[2]],
        [ctx.labelText("Category", "ವರ್ಗ"), CATEGORY_LABEL[info[0]]],
        [ctx.labelText("Order", "ಕ್ರಮ"), (checkNames().indexOf(n) + 1) + " / " + checkNames().length],
        [ctx.labelText("Failed in", "ವಿಫಲ"), ui.plural(st.data.failed_checks[n] || 0, "decision", "decisions")],
        [ctx.labelText("Can be changed here?", "ಇಲ್ಲಿ ಬದಲಿಸಬಹುದೇ?"), ctx.labelText("No. Checks live in gateway code; admin mode cannot disable or reorder them.", "ಇಲ್ಲ.")]
      ].forEach(function (p) {
        kv.appendChild(ctx.el("dt", "", p[0]));
        kv.appendChild(ctx.el("dd", "", p[1]));
      });
      detail.appendChild(kv);
      var hits = st.feed.filter(function (e) {
        return (e.failed || []).some(function (f) {
          return f.check === n;
        });
      }).slice(-6).reverse();
      detail.appendChild(ctx.el("span", "ref-eyebrow", ctx.labelText("RECENT DECISIONS FAILING THIS CHECK", "ಇತ್ತೀಚಿನ ನಿರ್ಧಾರಗಳು")));
      if (!hits.length) {
        detail.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("None recorded.", "ಇಲ್ಲ.")));
      }
      hits.forEach(function (e) {
        var b = ctx.el("button", "stream-item");
        b.type = "button";
        var top = ctx.el("div", "stream-top");
        top.appendChild(ctx.el("span", "mono", "#" + e.index + " · " + ui.timeOnly(e.time)));
        top.appendChild(ui.statusPill(ctx, ui.verdictLabel(e.verdict), ui.verdictTone(e.verdict)));
        b.appendChild(top);
        b.appendChild(ctx.el("span", "stream-title", ctx.formatInr(e.amount_paise) + " → " + e.payee_vpa));
        b.appendChild(ctx.el("span", "stream-sub", e.merchant_id + (e.simulated ? " · SIMULATED" : "")));
        b.addEventListener("click", function () {
          ui.openDetail(e.index);
        });
        detail.appendChild(b);
      });
    }

    async function load() {
      try {
        var res = await Promise.all([
          ctx.apiCall("GET", "/demo/patterns", undefined, false),
          ctx.apiCall("GET", "/demo/feed?after=-1", undefined, false)
        ]);
        st.data = res[0];
        st.feed = res[1].entries || [];
      } catch (err) {
        ctx.clearNode(kpis);
        kpis.appendChild(ctx.el("p", "muted", err.message));
        return;
      }
      var d = st.data;
      var blocked = st.feed.filter(function (e) {
        return e.verdict === "BLOCKED";
      }).length;
      var firing = checkNames().filter(function (n) {
        return d.failed_checks[n];
      }).length;
      var totalFails = Object.keys(d.failed_checks).reduce(function (s, k) {
        return s + d.failed_checks[k];
      }, 0);
      var techTotal = Object.keys(d.techniques).reduce(function (s, k) {
        return s + d.techniques[k];
      }, 0);
      ctx.clearNode(kpis);
      kpis.appendChild(ui.kpiStrip(ctx, [
        { label: ctx.labelText("Decisions analysed", "ವಿಶ್ಲೇಷಿತ"), value: d.decisions, sub: blocked + ctx.labelText(" blocked", " ತಡೆ"), tone: "gold" },
        { label: ctx.labelText("Rule hits", "ನಿಯಮ ಹಿಟ್"), value: totalFails, sub: ctx.labelText("Failed checks across blocks", "ವಿಫಲ ಪರಿಶೀಲನೆಗಳು"), tone: "danger" },
        { label: ctx.labelText("Active rules firing", "ಸಕ್ರಿಯ ನಿಯಮಗಳು"), value: firing + " / " + checkNames().length, sub: ctx.labelText("Deterministic gateway checks", "ನಿರ್ಧಾರಾತ್ಮಕ"), tone: "ok" },
        { label: ctx.labelText("Hiding techniques seen", "ಮರೆಮಾಡುವ ತಂತ್ರ"), value: techTotal, sub: ctx.labelText("Scam Lab + X-Ray scans", "ಸ್ಕ್ಯಾಮ್ ಲ್ಯಾಬ್ + ಎಕ್ಸ್-ರೇ"), tone: "warn" }
      ], "kpi-4"));
      drawCards();
      drawDetail();
      ctx.clearNode(techP.body);
      techP.body.appendChild(ui.barList(ctx, Object.keys(d.techniques).map(function (k) {
        return { label: k.replace(/_/g, " "), value: d.techniques[k] };
      }), ctx.labelText("No observations yet. Try Scam Lab or X-Ray.", "ಇನ್ನೂ ಇಲ್ಲ.")));
      ctx.clearNode(payeeP.body);
      payeeP.body.appendChild(ui.barList(ctx, Object.keys(d.repeat_payees).slice(0, 8).map(function (k) {
        return { label: k, value: d.repeat_payees[k], tone: "danger" };
      }), ctx.labelText("No payee seen more than once.", "ಇಲ್ಲ.")));
      ctx.clearNode(trendP.body);
      trendP.body.appendChild(ui.barList(ctx, Object.keys(d.blocked_trend).slice(-8).map(function (k) {
        return { label: k, value: d.blocked_trend[k], tone: "danger" };
      }), ctx.labelText("No blocked decisions yet.", "ಇನ್ನೂ ಇಲ್ಲ.")));
      note.textContent = d.note;
    }
    load();
  }

  window.DWARAPALA_SECTIONS = window.DWARAPALA_SECTIONS || {};
  window.DWARAPALA_SECTIONS.scamlab = [
    { id: "simulate", en: "Traffic Simulator", kn: "ಟ್ರಾಫಿಕ್ ಅನುಕರಣೆ", render: renderSimulator },
    { id: "patterns", en: "Fraud Patterns", kn: "ವಂಚನೆ ಮಾದರಿಗಳು", render: renderPatterns }
  ];
  window.DWARAPALA_CHECK_INFO = CHECK_INFO;
})();
