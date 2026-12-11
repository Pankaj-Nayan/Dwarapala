/* Dwarapala v1.1 — Watch: Overview, Alerts filter, detail drawer, Large payments, Map.
 * Real data only: /demo/overview, /demo/feed/{index}, /demo/alerts, /demo/large, /demo/map.
 * Text is rendered with textContent; the map is SVG built with DOM calls (no tiles, no keys).
 */
(function () {
  "use strict";

  var SVGNS = "http://www.w3.org/2000/svg";
  var ctxFn = function () {
    return window.DWARAPALA_APP.context();
  };
  var H = function () {
    return window.DWARAPALA_SECTION_HELPERS;
  };

  // ---------- detail drawer ----------

  function closeDrawer() {
    var old = document.getElementById("detail-drawer");
    if (old) {
      old.remove();
    }
  }

  async function openDetail(index) {
    var ctx = ctxFn();
    closeDrawer();
    var backdrop = ctx.el("div", "drawer-backdrop");
    backdrop.id = "detail-drawer";
    var drawer = ctx.el("div", "drawer");
    drawer.setAttribute("role", "dialog");
    drawer.setAttribute("aria-modal", "true");
    drawer.setAttribute("aria-label", "Decision detail");
    var head = ctx.el("div", "drawer-head");
    head.appendChild(ctx.el("h3", "", ctx.labelText("Decision #", "ನಿರ್ಧಾರ #") + index));
    var close = ctx.el("button", "pill pill-muted", ctx.labelText("Close", "ಮುಚ್ಚಿ"));
    close.type = "button";
    close.addEventListener("click", closeDrawer);
    head.appendChild(close);
    drawer.appendChild(head);
    var body = ctx.el("div", "drawer-body", ctx.labelText("Loading…", "ಲೋಡ್ ಆಗುತ್ತಿದೆ…"));
    drawer.appendChild(body);
    backdrop.appendChild(drawer);
    backdrop.addEventListener("click", function (e) {
      if (e.target === backdrop) {
        closeDrawer();
      }
    });
    document.addEventListener("keydown", function esc(e) {
      if (e.key === "Escape") {
        closeDrawer();
        document.removeEventListener("keydown", esc);
      }
    });
    document.body.appendChild(backdrop);
    close.focus();

    try {
      var d = await ctx.apiCall("GET", "/demo/feed/" + index, undefined, false);
      ctx.clearNode(body);
      var badge = ctx.el("span", "pill " + (d.verdict === "AUTHORIZED" ? "badge-authorized" : d.verdict === "BLOCKED" ? "badge-blocked" : "badge-skipped"), d.verdict);
      var top = ctx.el("div", "drawer-row");
      top.appendChild(badge);
      if (d.simulated) {
        top.appendChild(ctx.el("span", "tag-sim", "SIMULATED"));
      }
      if (d.city) {
        top.appendChild(ctx.el("span", "tag-city", d.city + " (simulated)"));
      }
      body.appendChild(top);
      var kv = ctx.el("dl", "kv-list");
      [
        ["Time", ctx.formatDateTime(d.time)],
        ["Shop", d.merchant_id],
        ["Pay to", d.payee_vpa],
        ["Amount", ctx.formatInr(d.amount_paise)],
        ["Item", (d.item_title || "-") + (d.item_id ? " (" + d.item_id + ")" : "")],
        ["Category", d.item_category],
        ["Mandate", d.mandate_id],
        ["Source", d.source],
        ["Agent note (never used to decide)", d.agent_note || "-"],
        ["Record hash", H().shortHash(d.record_hash)]
      ].forEach(function (pair) {
        kv.appendChild(ctx.el("dt", "", pair[0]));
        kv.appendChild(ctx.el("dd", "", String(pair[1] === null || pair[1] === undefined ? "-" : pair[1])));
      });
      body.appendChild(kv);
      var list = ctx.el("ul", "check-list");
      d.checks.forEach(function (c) {
        var li = ctx.el("li", c.passed ? "check-pass" : "check-fail");
        li.appendChild(ctx.el("span", "check-icon", c.passed ? "✓" : "✗"));
        li.appendChild(ctx.el("span", "check-name", c.check));
        li.appendChild(ctx.el("span", "check-reason", ctx.checkReasonText(c)));
        list.appendChild(li);
      });
      body.appendChild(list);
      var hook = window.DWARAPALA_REPORT_HOOK;
      if (hook) {
        hook(body, ctx, {
          kind: "decision",
          index: d.index,
          verdict: d.verdict,
          record_hash: d.record_hash,
          report_key: d.record_hash ? "decision/" + d.record_hash : null,
          summary: d.verdict + " " + ctx.formatInr(d.amount_paise) + " to " + d.payee_vpa
        });
      }
    } catch (err) {
      ctx.clearNode(body);
      body.appendChild(ctx.el("p", "muted", err.message));
    }
  }

  // ---------- Overview (top of the Live tab) ----------

  function statCard(ctx, label, value, cls, hash) {
    var card = ctx.el(hash ? "a" : "div", "ov-stat " + (cls || ""));
    if (hash) {
      card.href = hash;
    }
    card.appendChild(ctx.el("span", "ov-value", String(value)));
    card.appendChild(ctx.el("span", "ov-label", label));
    return card;
  }

  async function refreshOverview() {
    var host = document.getElementById("watch-overview");
    var screen = document.getElementById("screen-watch");
    if (!host || !screen || screen.classList.contains("hidden")) {
      return;
    }
    var ctx = ctxFn();
    var o;
    try {
      o = await ctx.apiCall("GET", "/demo/overview", undefined, false);
    } catch (_err) {
      return; // older server: keep the Live tab exactly as before
    }
    ctx.clearNode(host);
    var box = ctx.el("div", "control-panel");
    box.appendChild(ctx.el("h3", "", ctx.labelText("Overview", "ಅವಲೋಕನ")));
    var grid = ctx.el("div", "ov-grid");
    var sb = o.scoreboard;
    grid.appendChild(statCard(ctx, ctx.labelText("attacks blocked", "ದಾಳಿ ತಡೆ"), sb.attacks_blocked + " / " + sb.attacks_tried, "", null));
    grid.appendChild(
      statCard(ctx, ctx.labelText("Black Box", "ಬ್ಲ್ಯಾಕ್ ಬಾಕ್ಸ್") + " · " + (o.chain.ok ? ctx.labelText("intact", "ಸರಿ") : ctx.labelText("TAMPERED", "ಬದಲಾಗಿದೆ")), o.chain.count, o.chain.ok ? "ok" : "bad", "#blackbox")
    );
    grid.appendChild(
      statCard(ctx, ctx.labelText("family approvals waiting", "ಕುಟುಂಬ ಅನುಮೋದನೆ ಬಾಕಿ") + (o.approvals.expiring_soon ? " · " + o.approvals.expiring_soon + " soon" : ""), o.approvals.pending, o.approvals.pending ? "warn" : "", "#watch/large")
    );
    var alertCard = statCard(ctx, ctx.labelText("alerts", "ಎಚ್ಚರಿಕೆಗಳು"), o.alerts.count, o.alerts.count ? "warn" : "", null);
    alertCard.classList.add("clickable");
    alertCard.addEventListener("click", function () {
      setFilter("alerts");
    });
    grid.appendChild(alertCard);
    box.appendChild(grid);

    if (o.mandates.length) {
      var mbox = ctx.el("div", "ov-mandates");
      mbox.appendChild(ctx.el("div", "control-label", ctx.labelText("Mandates", "ಅನುಮತಿಗಳು")));
      o.mandates.slice(0, 3).forEach(function (m) {
        var row = ctx.el("a", "ov-mandate" + (m.active ? "" : " inactive"));
        row.href = "#ask";
        var pct = m.budget_paise ? Math.min(100, Math.round((m.spent_paise * 100) / m.budget_paise)) : 0;
        row.appendChild(ctx.el("span", "", m.item + " · " + ctx.formatInr(m.spent_paise) + " / " + ctx.formatInr(m.budget_paise) + (m.active ? "" : m.revoked ? " · revoked" : " · expired")));
        var bar = ctx.el("span", "ov-bar");
        var fill = ctx.el("span", "ov-bar-fill");
        fill.style.width = pct + "%";
        bar.appendChild(fill);
        row.appendChild(bar);
        mbox.appendChild(row);
      });
      box.appendChild(mbox);
    }

    var integ = ctx.el("div", "chip-row ov-integrations");
    [
      ["Telegram", o.integrations.telegram, "#family"],
      ["Razorpay test", o.integrations.razorpay, "#settings/status"],
      ["Agent Door", o.integrations.agent_door, "#agentdoor"],
      ["Passport", o.integrations.passport, "#passport"]
    ].forEach(function (x) {
      var a = ctx.el("a", "pill " + (x[1] ? "pill-gold" : "pill-muted"), x[0] + (x[1] ? " ✓" : " · not configured"));
      a.href = x[2];
      integ.appendChild(a);
    });
    box.appendChild(integ);

    if (o.latest_blocked.length) {
      var lb = ctx.el("div", "ov-latest");
      lb.appendChild(ctx.el("div", "control-label", ctx.labelText("Latest blocked", "ಇತ್ತೀಚೆಗೆ ತಡೆದವು")));
      o.latest_blocked.slice(0, 3).forEach(function (e) {
        var row = ctx.el("button", "ov-blocked");
        row.type = "button";
        row.textContent = "#" + e.index + " · " + ctx.formatInr(e.amount_paise) + " → " + e.payee_vpa + (e.simulated ? " · SIMULATED" : "");
        row.addEventListener("click", function () {
          openDetail(e.index);
        });
        lb.appendChild(row);
      });
      box.appendChild(lb);
    }
    host.appendChild(box);
  }

  // ---------- All / Alerts filter ----------

  var filterMode = "all";

  function setFilter(mode) {
    filterMode = mode;
    var ctx = ctxFn();
    var wrap = document.getElementById("watch-filter");
    if (!wrap) {
      return;
    }
    ctx.clearNode(wrap);
    [["all", ctx.labelText("All decisions", "ಎಲ್ಲಾ ನಿರ್ಧಾರಗಳು")], ["alerts", ctx.labelText("Alerts", "ಎಚ್ಚರಿಕೆಗಳು")]].forEach(function (m) {
      var b = ctx.el("button", "subtab-btn" + (filterMode === m[0] ? " active" : ""), m[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", filterMode === m[0] ? "true" : "false");
      b.addEventListener("click", function () {
        setFilter(m[0]);
      });
      wrap.appendChild(b);
    });
    document.getElementById("feed-list").classList.toggle("hidden", filterMode !== "all");
    document.getElementById("watch-alerts").classList.toggle("hidden", filterMode !== "alerts");
    if (filterMode === "alerts") {
      refreshAlerts();
    }
  }

  async function refreshAlerts() {
    var host = document.getElementById("watch-alerts");
    if (!host || host.classList.contains("hidden")) {
      return;
    }
    var ctx = ctxFn();
    try {
      var data = await ctx.apiCall("GET", "/demo/alerts", undefined, false);
      ctx.clearNode(host);
      if (!data.alerts.length) {
        host.appendChild(ctx.el("p", "muted", ctx.labelText("No alerts. Fraud-signal blocks, Passport tampering, speed-limit trips, Shield flags and expiring approvals appear here.", "ಯಾವುದೇ ಎಚ್ಚರಿಕೆ ಇಲ್ಲ.")));
        return;
      }
      data.alerts.forEach(function (a) {
        var row = ctx.el(a.index !== null ? "button" : "div", "feed-item alert-item alert-" + a.severity);
        if (a.index !== null) {
          row.type = "button";
          row.addEventListener("click", function () {
            openDetail(a.index);
          });
        }
        var top = ctx.el("div", "feed-top");
        var left = ctx.el("span", "", a.title);
        if (a.simulated) {
          left.appendChild(ctx.el("span", "tag-sim", "SIMULATED"));
        }
        top.appendChild(left);
        top.appendChild(ctx.el("span", "muted", ctx.formatDateTime(a.time)));
        row.appendChild(top);
        if (a.payee_vpa) {
          row.appendChild(ctx.el("div", "feed-sub", ctx.formatInr(a.amount_paise) + " → " + a.payee_vpa + (a.index !== null ? " · #" + a.index : "")));
        }
        host.appendChild(row);
      });
    } catch (err) {
      ctx.clearNode(host);
      host.appendChild(ctx.el("p", "muted", err.message));
    }
  }

  // ---------- Large payments sub-tab ----------

  var largeTimer = null;

  function renderLarge(panel, ctx) {
    if (largeTimer) {
      clearInterval(largeTimer);
      largeTimer = null;
    }
    var box = ctx.el("div", "control-panel");
    box.appendChild(ctx.el("h3", "", ctx.labelText("Large payments", "ದೊಡ್ಡ ಪಾವತಿಗಳು")));
    box.appendChild(H().note(ctx, ctx.labelText(
      "Decisions at or above the amount below, and every family approval with its state. Read-only: approving stays with the family (Telegram) or the user.",
      "ಕೆಳಗಿನ ಮೊತ್ತಕ್ಕಿಂತ ಹೆಚ್ಚಿನ ಪಾವತಿಗಳು ಮತ್ತು ಕುಟುಂಬ ಅನುಮೋದನೆಗಳು. ಇಲ್ಲಿ ಅನುಮೋದಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ."
    )));
    var form = ctx.el("form", "admin-form");
    var input = ctx.el("input", "text-input");
    input.type = "number";
    input.min = "1";
    input.step = "1";
    input.value = String(window.DWARAPALA_LARGE_RS || 2500);
    input.setAttribute("aria-label", "Minimum amount in rupees");
    var btn = ctx.el("button", "pill pill-gold", ctx.labelText("Show ≥ Rs", "ತೋರಿಸಿ ≥ Rs"));
    btn.type = "submit";
    form.appendChild(btn);
    form.appendChild(input);
    box.appendChild(form);
    var out = ctx.el("div", "");
    box.appendChild(out);
    panel.appendChild(box);

    async function load() {
      var rs = Math.max(1, Math.round(Number(input.value) || 2500));
      window.DWARAPALA_LARGE_RS = rs;
      try {
        var data = await ctx.apiCall("GET", "/demo/large?min_paise=" + rs * 100, undefined, false);
        draw(data);
      } catch (err) {
        ctx.clearNode(out);
        out.appendChild(ctx.el("p", "muted", err.message));
      }
    }

    function draw(data) {
      ctx.clearNode(out);
      out.appendChild(ctx.el("div", "control-label", ctx.labelText("Family approvals", "ಕುಟುಂಬ ಅನುಮೋದನೆಗಳು") + " (" + data.approvals.length + ")"));
      if (!data.approvals.length) {
        out.appendChild(ctx.el("p", "muted", ctx.labelText("None yet. Turn on “Family approval above Rs 2,500” in Shop Safe and buy BeatMart (Rs 2,799).", "ಇನ್ನೂ ಇಲ್ಲ.")));
      }
      var counters = [];
      data.approvals.forEach(function (a) {
        var row = ctx.el("button", "feed-item approval-" + a.state);
        row.type = "button";
        row.addEventListener("click", function () {
          openDetail(a.index);
        });
        var top = ctx.el("div", "feed-top");
        top.appendChild(ctx.el("span", "", ctx.formatInr(a.amount_paise) + " → " + a.payee_vpa));
        var st = ctx.el("span", "pill state-" + a.state, a.state.toUpperCase());
        top.appendChild(st);
        row.appendChild(top);
        if (a.state === "pending") {
          var cd = ctx.el("div", "feed-sub", "");
          counters.push({ node: cd, left: a.seconds_left });
          row.appendChild(cd);
        } else {
          row.appendChild(ctx.el("div", "feed-sub", ctx.formatDateTime(a.time) + " · #" + a.index));
        }
        out.appendChild(row);
      });
      out.appendChild(ctx.el("div", "control-label", ctx.labelText("Decisions ≥ ", "ನಿರ್ಧಾರಗಳು ≥ ") + ctx.formatInr(data.min_paise) + " (" + data.decisions.length + ")"));
      if (!data.decisions.length) {
        out.appendChild(ctx.el("p", "muted", ctx.labelText("No decisions at or above this amount yet.", "ಇನ್ನೂ ಇಲ್ಲ.")));
      }
      data.decisions.forEach(function (e) {
        var row = ctx.el("button", "feed-item " + (e.verdict === "AUTHORIZED" ? "verdict-authorized" : "verdict-blocked"));
        row.type = "button";
        row.addEventListener("click", function () {
          openDetail(e.index);
        });
        var top = ctx.el("div", "feed-top");
        var left = ctx.el("span", "", "#" + e.index + " • " + e.verdict + " • " + ctx.formatInr(e.amount_paise));
        if (e.simulated) {
          left.appendChild(ctx.el("span", "tag-sim", "SIMULATED"));
        }
        top.appendChild(left);
        top.appendChild(ctx.el("span", "muted", ctx.formatDateTime(e.time)));
        row.appendChild(top);
        row.appendChild(ctx.el("div", "feed-sub", e.merchant_id + " → " + e.payee_vpa));
        out.appendChild(row);
      });
      function tick() {
        counters.forEach(function (c) {
          c.left = Math.max(0, c.left - 1);
          var m = Math.floor(c.left / 60);
          var s = c.left % 60;
          c.node.textContent = c.left > 0
            ? ctx.labelText("Expires in ", "ಅವಧಿ ಮುಗಿಯಲು ") + m + ":" + (s < 10 ? "0" : "") + s
            : ctx.labelText("Expired (blocked, spend released)", "ಅವಧಿ ಮುಗಿದಿದೆ");
        });
      }
      tick();
      if (counters.length) {
        largeTimer = setInterval(function () {
          if (!document.body.contains(out)) {
            clearInterval(largeTimer);
            largeTimer = null;
            return;
          }
          tick();
        }, 1000);
      }
    }

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      load();
    });
    load();
  }

  // ---------- Map sub-tab ----------

  // Simplified Karnataka outline (lon, lat). Not to scale for borders; demo only.
  var OUTLINE = [
    [77.45, 18.45], [77.05, 18.25], [76.75, 17.95], [76.4, 17.6], [75.95, 17.45], [75.55, 17.4],
    [75.25, 17.15], [74.85, 16.95], [74.45, 16.6], [74.3, 16.2], [74.1, 15.75], [74.15, 15.35],
    [74.05, 14.95], [74.35, 14.45], [74.55, 13.95], [74.7, 13.4], [74.85, 12.85], [75.1, 12.45],
    [75.5, 12.25], [75.9, 11.95], [76.3, 11.65], [76.8, 11.6], [77.3, 11.75], [77.7, 12.05],
    [77.7, 12.6], [78.15, 12.75], [78.55, 13.05], [78.4, 13.55], [78.0, 13.85], [77.45, 14.0],
    [77.1, 14.45], [77.2, 14.9], [76.95, 15.3], [77.25, 15.75], [77.55, 16.2], [77.45, 16.7],
    [77.5, 17.3], [77.75, 17.75], [77.7, 18.2]
  ];

  function px(lon, lat) {
    return [Math.round((lon - 73.7) * 100), Math.round((18.75 - lat) * 100)];
  }

  function svgEl(tag, attrs) {
    var n = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) {
      n.setAttribute(k, String(attrs[k]));
    });
    return n;
  }

  function renderMap(panel, ctx) {
    var box = ctx.el("div", "control-panel");
    box.appendChild(ctx.el("h3", "", ctx.labelText("Payment map", "ಪಾವತಿ ನಕ್ಷೆ")));
    var warn = ctx.el("p", "sim-banner", ctx.labelText("Locations are simulated for the demo. The gateway never sees or uses them.", "ಸ್ಥಳಗಳು ಡೆಮೊಗಾಗಿ ಕಾಲ್ಪನಿಕ. ಗೇಟ್‌ವೇ ಅವುಗಳನ್ನು ಬಳಸುವುದಿಲ್ಲ."));
    box.appendChild(warn);
    var wrap = ctx.el("div", "map-wrap");
    box.appendChild(wrap);
    var legend = ctx.el("div", "chip-row map-legend");
    legend.appendChild(ctx.el("span", "legend-dot legend-blocked", ctx.labelText("mostly blocked", "ಹೆಚ್ಚಾಗಿ ತಡೆ")));
    legend.appendChild(ctx.el("span", "legend-dot legend-authorized", ctx.labelText("mostly authorized", "ಹೆಚ್ಚಾಗಿ ಅನುಮತಿ")));
    legend.appendChild(ctx.el("span", "legend-dot legend-none", ctx.labelText("no payments", "ಪಾವತಿ ಇಲ್ಲ")));
    box.appendChild(legend);
    var foot = ctx.el("p", "muted section-note", "");
    box.appendChild(foot);
    var list = ctx.el("div", "map-list");
    box.appendChild(list);
    panel.appendChild(box);

    ctx.apiCall("GET", "/demo/map", undefined, false).then(function (data) {
      var svg = svgEl("svg", { viewBox: "0 0 520 740", role: "img", "aria-label": "Simplified map of Karnataka with simulated payment locations", class: "map-svg" });
      var d = OUTLINE.map(function (p, i) {
        var xy = px(p[0], p[1]);
        return (i ? "L" : "M") + xy[0] + " " + xy[1];
      }).join(" ") + " Z";
      svg.appendChild(svgEl("path", { d: d, class: "map-land" }));
      var total = 0;
      data.cities.forEach(function (c) {
        var n = c.authorized + c.blocked + c.pending;
        total += n;
        var xy = px(c.lon, c.lat);
        var cls = n === 0 ? "map-dot none" : c.blocked >= c.authorized + c.pending ? "map-dot blocked" : "map-dot authorized";
        var r = n === 0 ? 5 : Math.min(26, 8 + Math.sqrt(n) * 4);
        var g = svgEl("g", { class: "map-city" });
        var circle = svgEl("circle", { cx: xy[0], cy: xy[1], r: r, class: cls });
        var title = svgEl("title", {});
        title.textContent = c.city + ": " + c.authorized + " authorized, " + c.blocked + " blocked, " + c.pending + " pending (simulated)";
        circle.appendChild(title);
        g.appendChild(circle);
        var label = svgEl("text", { x: xy[0] + r + 4, y: xy[1] + 5, class: "map-label" });
        label.textContent = c.city + (n ? " " + n : "");
        g.appendChild(label);
        svg.appendChild(g);
        if (n) {
          list.appendChild(ctx.el("div", "map-row", c.city + " · " + c.authorized + " ✓ · " + c.blocked + " ✗" + (c.pending ? " · " + c.pending + " ⏳" : "")));
        }
      });
      wrap.appendChild(svg);
      foot.textContent = total
        ? ctx.labelText("Simplified outline, not an exact border. ", "ಸರಳೀಕೃತ ರೇಖೆ. ") + data.untagged + ctx.labelText(" decisions have no simulated city.", " ನಿರ್ಧಾರಗಳಿಗೆ ಊರು ಇಲ್ಲ.")
        : ctx.labelText("No located payments yet. Scam Lab → Simulate traffic adds simulated cities.", "ಇನ್ನೂ ಇಲ್ಲ. ಸ್ಕ್ಯಾಮ್ ಲ್ಯಾಬ್ → ಟ್ರಾಫಿಕ್ ಅನುಕರಣೆ ಬಳಸಿ.");
    }).catch(function (err) {
      wrap.appendChild(ctx.el("p", "muted", err.message));
    });
  }

  // ---------- register ----------

  window.DWARAPALA_SECTIONS = window.DWARAPALA_SECTIONS || {};
  window.DWARAPALA_SECTIONS.watch = [
    { id: "large", en: "Large payments", kn: "ದೊಡ್ಡ ಪಾವತಿಗಳು", render: renderLarge },
    { id: "map", en: "Map", kn: "ನಕ್ಷೆ", render: renderMap }
  ];

  window.DWARAPALA_WATCH = { openDetail: openDetail, refreshOverview: refreshOverview };

  document.addEventListener("DOMContentLoaded", function () {
    // app.js finishes its own init first (same event, registered earlier).
    setTimeout(function () {
      if (!window.DWARAPALA_APP) {
        return;
      }
      setFilter("all");
      refreshOverview();
      setTimeout(refreshOverview, 900); // first load straight onto #watch
      setInterval(function () {
        refreshOverview();
        refreshAlerts();
      }, 4000);
      window.addEventListener("hashchange", function () {
        setTimeout(refreshOverview, 50);
      });
    }, 0);
  });
})();
