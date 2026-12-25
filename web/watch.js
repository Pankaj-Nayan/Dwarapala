/* Dwarapala v1.1 — Watch: Live ledger + alert queue, Overview (command center), Large payments, Map.
 * Layouts follow the UPI Shield admin reference screens; data is REAL Dwarapala data only:
 * /demo/overview, /demo/feed, /demo/feed/{index}, /demo/alerts, /demo/large, /demo/map.
 * All API text goes through textContent (ctx.el). The map uses vendored Leaflet (web/vendor/leaflet)
 * with Esri dark / OpenStreetMap tiles and falls back to an offline SVG map when tiles fail.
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
  var SIM_NOTE_EN = "Locations are simulated for the demo; the gateway never uses them.";
  var SIM_NOTE_KN = "ಸ್ಥಳಗಳು ಡೆಮೊಗಾಗಿ ಕಾಲ್ಪನಿಕ; ಗೇಟ್‌ವೇ ಅವುಗಳನ್ನು ಎಂದಿಗೂ ಬಳಸುವುದಿಲ್ಲ.";

  // ---------- small shared UI pieces (reference layout, Dwarapala palette) ----------

  function verdictTone(v) {
    return v === "AUTHORIZED" ? "ok" : v === "BLOCKED" ? "danger" : "warn";
  }

  function verdictLabel(v) {
    return v === "PENDING_APPROVAL" ? "PENDING" : v;
  }

  function statusPill(ctx, text, tone) {
    return ctx.el("span", "status-pill tone-" + (tone || "muted"), text);
  }

  function timeOnly(iso) {
    var d = new Date(iso);
    return isNaN(d.getTime()) ? "-" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }

  function pageHead(ctx, badge, title, sub, actions) {
    var head = ctx.el("div", "ref-head");
    var left = ctx.el("div", "ref-head-text");
    left.appendChild(ctx.el("span", "ref-badge", badge));
    left.appendChild(ctx.el("h3", "ref-title", title));
    if (sub) {
      left.appendChild(ctx.el("p", "ref-sub", sub));
    }
    head.appendChild(left);
    if (actions && actions.length) {
      var right = ctx.el("div", "ref-actions");
      actions.forEach(function (a) {
        right.appendChild(a);
      });
      head.appendChild(right);
    }
    return head;
  }

  function linkBtn(ctx, text, hash, primary) {
    var a = ctx.el("a", primary ? "ref-btn ref-btn-primary" : "ref-btn", text);
    a.href = hash;
    return a;
  }

  function livePill(ctx, text) {
    var s = ctx.el("span", "live-pill");
    s.appendChild(ctx.el("span", "live-dot"));
    s.appendChild(document.createTextNode(text));
    return s;
  }

  // items: [{label, value, sub, tone, onClick}]
  function kpiStrip(ctx, items, cls) {
    var grid = ctx.el("div", "kpi-strip " + (cls || ""));
    items.forEach(function (it) {
      var tile = ctx.el(it.onClick || it.href ? "a" : "div", "kpi-tile" + (it.tone ? " tone-" + it.tone : ""));
      if (it.href) {
        tile.href = it.href;
      }
      if (it.onClick) {
        tile.href = "#";
        tile.addEventListener("click", function (e) {
          e.preventDefault();
          it.onClick();
        });
      }
      tile.appendChild(ctx.el("span", "kpi-label", it.label));
      var valueText = String(it.value);
      // long values (lakh-sized amounts) scale to the tile instead of wrapping
      tile.appendChild(ctx.el("span", valueText.length > 9 ? "kpi-value kpi-value-long" : "kpi-value", valueText));
      if (it.sub) {
        tile.appendChild(ctx.el("span", "kpi-sub", it.sub));
      }
      grid.appendChild(tile);
    });
    return grid;
  }

  function panel(ctx, title, linkText, linkTarget) {
    var box = ctx.el("div", "ref-panel");
    var head = ctx.el("div", "ref-panel-head");
    head.appendChild(ctx.el("h4", "", title));
    if (linkText) {
      var a = ctx.el("a", "ref-link", linkText + " →");
      if (typeof linkTarget === "function") {
        a.href = "#";
        a.addEventListener("click", function (e) {
          e.preventDefault();
          linkTarget();
        });
      } else {
        a.href = linkTarget;
      }
      head.appendChild(a);
    }
    box.appendChild(head);
    var body = ctx.el("div", "ref-panel-body");
    box.appendChild(body);
    return { node: box, body: body, head: head };
  }

  function selectBox(ctx, label, options, value, onChange) {
    var s = ctx.el("select", "ref-select");
    s.setAttribute("aria-label", label);
    options.forEach(function (o) {
      var opt = ctx.el("option", "", o[1]);
      opt.value = o[0];
      s.appendChild(opt);
    });
    s.value = value;
    s.addEventListener("change", function () {
      onChange(s.value);
    });
    return s;
  }

  function searchBox(ctx, placeholder, value, onInput) {
    var wrap = ctx.el("label", "ref-search");
    wrap.appendChild(ctx.el("span", "ref-search-icon", "⌕"));
    var input = ctx.el("input", "");
    input.type = "search";
    input.placeholder = placeholder;
    input.setAttribute("aria-label", placeholder);
    input.value = value || "";
    input.addEventListener("input", function () {
      onInput(input.value);
    });
    wrap.appendChild(input);
    return wrap;
  }

  // columns: [{label, cell(row) -> Node|string}]; rows -> table that becomes cards on phones.
  function dataTable(ctx, columns, rows, emptyText, onRow) {
    var wrap = ctx.el("div", "ref-table-wrap");
    var table = ctx.el("table", "ref-table");
    var thead = ctx.el("thead");
    var hr = ctx.el("tr");
    columns.forEach(function (c) {
      hr.appendChild(ctx.el("th", "", c.label));
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = ctx.el("tbody");
    if (!rows.length) {
      var tr = ctx.el("tr", "ref-empty-row");
      var td = ctx.el("td", "ref-empty", emptyText);
      td.colSpan = columns.length;
      tr.appendChild(td);
      tbody.appendChild(tr);
    }
    rows.forEach(function (row) {
      var tr = ctx.el("tr");
      if (onRow) {
        tr.className = "clickable";
        tr.tabIndex = 0;
        tr.addEventListener("click", function () {
          onRow(row);
        });
        tr.addEventListener("keydown", function (e) {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onRow(row);
          }
        });
      }
      columns.forEach(function (c) {
        var td = ctx.el("td");
        td.setAttribute("data-label", c.label);
        var v = c.cell(row);
        if (v instanceof Node) {
          td.appendChild(v);
        } else {
          td.textContent = v === null || v === undefined ? "-" : String(v);
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function stack(ctx, main, sub, mainCls) {
    var d = ctx.el("div", "cell-stack");
    d.appendChild(ctx.el("span", "cell-main " + (mainCls || ""), main));
    if (sub) {
      d.appendChild(ctx.el("span", "cell-sub", sub));
    }
    return d;
  }

  function verdictCell(ctx, e) {
    var d = ctx.el("div", "cell-stack");
    var top = ctx.el("div", "cell-row");
    top.appendChild(statusPill(ctx, verdictLabel(e.verdict), verdictTone(e.verdict)));
    if (e.simulated) {
      top.appendChild(ctx.el("span", "tag-sim", "SIMULATED"));
    }
    d.appendChild(top);
    if (e.failed && e.failed.length) {
      d.appendChild(ctx.el("span", "cell-reason", ctx.keepMoney(e.failed.map(function (f) {
        return f.reason || f.check;
      }).join("; "))));
    }
    return d;
  }

  function locationCell(ctx, e) {
    if (!e.city) {
      return stack(ctx, "—", ctx.labelText("no location", "ಸ್ಥಳ ಇಲ್ಲ"));
    }
    return stack(ctx, "⌖ " + e.city, ctx.labelText("simulated", "ಕಾಲ್ಪನಿಕ"));
  }

  function plural(n, one, many) {
    return n + " " + (n === 1 ? one : many);
  }

  // rows: [{label, value, sub?, tone?, onClick?}] -> labelled horizontal bars (gold by default)
  function barList(ctx, rows, emptyText) {
    var box = ctx.el("div", "bar-list");
    if (!rows.length) {
      box.appendChild(ctx.el("p", "ref-empty-inline", emptyText || "No data yet."));
      return box;
    }
    var max = Math.max.apply(null, rows.map(function (r) {
      return r.value;
    }).concat([1]));
    rows.forEach(function (r) {
      var row = ctx.el(r.onClick ? "button" : "div", "bar-row" + (r.tone ? " tone-" + r.tone : ""));
      if (r.onClick) {
        row.type = "button";
        row.addEventListener("click", r.onClick);
      }
      var top = ctx.el("div", "bar-top");
      top.appendChild(ctx.el("span", "bar-label", r.label));
      top.appendChild(ctx.el("span", "bar-value mono", String(r.value)));
      row.appendChild(top);
      var track = ctx.el("span", "bar-track");
      var fill = ctx.el("span", "bar-fill");
      fill.style.width = Math.max(2, Math.round((r.value * 100) / max)) + "%";
      track.appendChild(fill);
      row.appendChild(track);
      if (r.sub) {
        row.appendChild(ctx.el("span", "cell-sub", r.sub));
      }
      box.appendChild(row);
    });
    return box;
  }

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
    var titleBox = ctx.el("div", "");
    titleBox.appendChild(ctx.el("span", "ref-badge", ctx.labelText("DECISION INSPECTOR", "ನಿರ್ಧಾರ ಪರಿಶೀಲಕ")));
    titleBox.appendChild(ctx.el("h3", "", ctx.labelText("Decision #", "ನಿರ್ಧಾರ #") + index));
    head.appendChild(titleBox);
    var close = ctx.el("button", "ref-btn", ctx.labelText("Close", "ಮುಚ್ಚಿ"));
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
      var top = ctx.el("div", "drawer-row");
      top.appendChild(statusPill(ctx, verdictLabel(d.verdict), verdictTone(d.verdict)));
      if (d.simulated) {
        top.appendChild(ctx.el("span", "tag-sim", "SIMULATED"));
      }
      if (d.city) {
        top.appendChild(ctx.el("span", "tag-city", d.city + " (simulated)"));
      }
      body.appendChild(top);
      body.appendChild(ctx.el("div", "drawer-amount", ctx.formatInr(d.amount_paise)));
      var kv = ctx.el("dl", "kv-list");
      [
        ["Time", ctx.formatDateTime(d.time)],
        ["Shop", d.merchant_id],
        ["Pay to", d.payee_vpa],
        ["Item", (d.item_title || "-") + (d.item_id ? " (" + d.item_id + ")" : "")],
        ["Category", d.item_category],
        ["Mandate", d.mandate_id],
        ["Agent", d.agent || "-"],
        ["Source", d.source],
        ["Agent note (never used to decide)", d.agent_note || "-"],
        ["Record hash", H().shortHash(d.record_hash)]
      ].forEach(function (pair) {
        kv.appendChild(ctx.el("dt", "", pair[0]));
        kv.appendChild(ctx.el("dd", "", String(pair[1] === null || pair[1] === undefined ? "-" : pair[1])));
      });
      if (d.explanation && window.DWARAPALA_WHY) {
        body.appendChild(window.DWARAPALA_WHY.render(d.explanation));
      }
      body.appendChild(kv);
      var passed = d.checks.filter(function (c) {
        return c.passed;
      }).length;
      body.appendChild(ctx.el("div", "control-label", ctx.labelText("Gateway checks", "ಗೇಟ್‌ವೇ ಪರಿಶೀಲನೆಗಳು") + " · " + passed + " / " + d.checks.length));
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

  // ---------- Live: ledger table + alert queue (reference: transactions + alerts) ----------

  var ledger = { entries: [], mode: "all", q: "", verdict: "ALL", origin: "ALL", check: "ALL", alertCount: null };
  var hiddenAlerts = {};
  try {
    hiddenAlerts = JSON.parse(sessionStorage.getItem("dwarapala_hidden_alerts") || "{}") || {};
  } catch (_e) {
    hiddenAlerts = {};
  }

  function matchesLedger(e) {
    if (ledger.verdict !== "ALL" && e.verdict !== ledger.verdict) {
      return false;
    }
    if (ledger.origin === "SIM" && !e.simulated) {
      return false;
    }
    if (ledger.origin === "REAL" && e.simulated) {
      return false;
    }
    if (ledger.check !== "ALL" && !(e.failed || []).some(function (f) {
      return f.check === ledger.check;
    })) {
      return false;
    }
    var q = ledger.q.trim().toLowerCase();
    if (!q) {
      return true;
    }
    var hay = ["#" + e.index, e.merchant_id, e.payee_vpa, e.city || "", String(Math.round(e.amount_paise / 100)), e.verdict, e.agent || ""]
      .join(" ")
      .toLowerCase();
    return hay.indexOf(q) !== -1;
  }

  function buildLedgerHead() {
    var host = document.getElementById("watch-ledger-head");
    if (!host) {
      return;
    }
    var ctx = ctxFn();
    ctx.clearNode(host);
    var countPill = ctx.el("span", "ref-count", "");
    countPill.id = "ledger-count";
    host.appendChild(pageHead(
      ctx,
      ctx.labelText("LIVE LEDGER · DETERMINISTIC", "ನೇರ ದಾಖಲೆ"),
      ctx.labelText("Live decisions & alerts", "ನೇರ ನಿರ್ಧಾರಗಳು ಮತ್ತು ಎಚ್ಚರಿಕೆಗಳು"),
      ctx.labelText("Every payment request the gateway judged, newest first. Tap a row for all 13 check reasons.", "ಪ್ರತಿ ಪಾವತಿ ನಿರ್ಧಾರ. ಸಾಲನ್ನು ಒತ್ತಿ."),
      [countPill]
    ));

    var tabs = ctx.el("div", "ref-tabs");
    tabs.setAttribute("role", "group");
    tabs.setAttribute("aria-label", "Feed filter");
    [["all", ctx.labelText("All decisions", "ಎಲ್ಲಾ ನಿರ್ಧಾರಗಳು")], ["alerts", ctx.labelText("Alert queue", "ಎಚ್ಚರಿಕೆಗಳು")]].forEach(function (m) {
      var b = ctx.el("button", "ref-tab" + (ledger.mode === m[0] ? " active" : ""), m[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", ledger.mode === m[0] ? "true" : "false");
      if (m[0] === "alerts") {
        var badge = ctx.el("span", "ref-tab-badge", ledger.alertCount === null ? "" : String(ledger.alertCount));
        badge.id = "alert-tab-badge";
        b.appendChild(badge);
      }
      b.addEventListener("click", function () {
        setFilter(m[0]);
      });
      tabs.appendChild(b);
    });
    host.appendChild(tabs);

    if (ledger.mode === "all") {
      var bar = ctx.el("div", "ref-filterbar");
      bar.appendChild(searchBox(ctx, ctx.labelText("Search #, shop, payee, city, amount…", "ಹುಡುಕಿ…"), ledger.q, function (v) {
        ledger.q = v;
        renderLedger();
      }));
      var sels = ctx.el("div", "ref-filter-selects");
      sels.appendChild(selectBox(ctx, "Verdict", [["ALL", "All verdicts"], ["AUTHORIZED", "Authorized"], ["BLOCKED", "Blocked"], ["PENDING_APPROVAL", "Pending approval"]], ledger.verdict, function (v) {
        ledger.verdict = v;
        renderLedger();
      }));
      sels.appendChild(selectBox(ctx, "Origin", [["ALL", "Real + simulated"], ["REAL", "Real only"], ["SIM", "Simulated only"]], ledger.origin, function (v) {
        ledger.origin = v;
        renderLedger();
      }));
      var checkSel = selectBox(ctx, "Failed check", [["ALL", "Any check result"]], ledger.check, function (v) {
        ledger.check = v;
        renderLedger();
      });
      checkSel.id = "ledger-check-filter";
      sels.appendChild(checkSel);
      bar.appendChild(sels);
      host.appendChild(bar);
    }
  }

  function syncCheckOptions() {
    var sel = document.getElementById("ledger-check-filter");
    if (!sel) {
      return;
    }
    var seen = {};
    ledger.entries.forEach(function (e) {
      (e.failed || []).forEach(function (f) {
        seen[f.check] = true;
      });
    });
    var names = Object.keys(seen).sort();
    if (sel.options.length === names.length + 1) {
      return;
    }
    while (sel.options.length > 1) {
      sel.remove(1);
    }
    names.forEach(function (n) {
      var opt = document.createElement("option");
      opt.value = n;
      opt.textContent = "Failed: " + n;
      sel.appendChild(opt);
    });
    sel.value = seen[ledger.check] ? ledger.check : "ALL";
  }

  function renderLedger(entries) {
    if (entries) {
      ledger.entries = entries;
    }
    var list = document.getElementById("feed-list");
    if (!list) {
      return;
    }
    var ctx = ctxFn();
    syncCheckOptions();
    var rows = ledger.entries.slice().reverse().filter(matchesLedger);
    var count = document.getElementById("ledger-count");
    if (count) {
      count.textContent = ctx.labelText("Ledger entries: ", "ದಾಖಲೆಗಳು: ") + rows.length + (rows.length !== ledger.entries.length ? " / " + ledger.entries.length : "");
    }
    ctx.clearNode(list);
    list.appendChild(dataTable(ctx, [
      { label: "Decision", cell: function (e) {
        return stack(ctx, "#" + e.index, timeOnly(e.time), "mono");
      } },
      { label: "Shop / Payee", cell: function (e) {
        return stack(ctx, e.merchant_id, e.payee_vpa);
      } },
      { label: "Location", cell: function (e) {
        return locationCell(ctx, e);
      } },
      { label: "Agent", cell: function (e) {
        return stack(ctx, e.agent || "agent", e.source || "-");
      } },
      { label: "Amount", cell: function (e) {
        return ctx.el("span", "cell-amount", ctx.formatInr(e.amount_paise));
      } },
      { label: "Verdict & reason", cell: function (e) {
        return verdictCell(ctx, e);
      } }
    ], rows, ledger.entries.length
      ? ctx.labelText("No decisions match these filters.", "ಹೊಂದುವ ನಿರ್ಧಾರಗಳಿಲ್ಲ.")
      : ctx.labelText("No decisions recorded yet. Run a purchase in Shop Safe.", "ಇನ್ನೂ ನಿರ್ಧಾರಗಳಿಲ್ಲ. ಶಾಪ್ ಸೇಫ್‌ನಲ್ಲಿ ಖರೀದಿ ಮಾಡಿ."), function (e) {
      openDetail(e.index);
    }));
  }

  function setFilter(mode) {
    ledger.mode = mode;
    buildLedgerHead();
    var feed = document.getElementById("feed-list");
    var alertsHost = document.getElementById("watch-alerts");
    if (!feed || !alertsHost) {
      return;
    }
    feed.classList.toggle("hidden", mode !== "all");
    alertsHost.classList.toggle("hidden", mode !== "alerts");
    if (mode === "all") {
      renderLedger();
    } else {
      refreshAlerts();
    }
  }

  function alertKey(a) {
    return a.kind + "/" + (a.request_id || a.time);
  }

  function saveHidden() {
    try {
      sessionStorage.setItem("dwarapala_hidden_alerts", JSON.stringify(hiddenAlerts));
    } catch (_e) {
      /* private mode: keep in memory */
    }
  }

  var KIND_LABEL = {
    fraud_block: "Fraud signal block",
    passport_tamper: "Passport tampering",
    rate_limit: "Speed limit tripped",
    shield_flag: "Shield flag",
    approval_expiring: "Approval expiring"
  };

  async function refreshAlerts() {
    var ctx = ctxFn();
    var data;
    try {
      data = await ctx.apiCall("GET", "/demo/alerts", undefined, false);
    } catch (err) {
      var h0 = document.getElementById("watch-alerts");
      if (h0 && !h0.classList.contains("hidden")) {
        ctx.clearNode(h0);
        h0.appendChild(ctx.el("p", "muted", err.message));
      }
      return;
    }
    ledger.alertCount = data.count;
    var badge = document.getElementById("alert-tab-badge");
    if (badge) {
      badge.textContent = String(data.count);
    }
    var host = document.getElementById("watch-alerts");
    if (!host || host.classList.contains("hidden")) {
      return;
    }
    ctx.clearNode(host);
    var visible = data.alerts.filter(function (a) {
      return !hiddenAlerts[alertKey(a)];
    });
    var hiddenCount = data.alerts.length - visible.length;
    var qhead = ctx.el("div", "ref-panel-head queue-head");
    qhead.appendChild(ctx.el("h4", "", ctx.labelText("Alert queue", "ಎಚ್ಚರಿಕೆ ಸರತಿ")));
    var right = ctx.el("div", "cell-row");
    right.appendChild(statusPill(ctx, visible.length + ctx.labelText(" active", " ಸಕ್ರಿಯ"), visible.length ? "danger" : "muted"));
    if (hiddenCount) {
      var show = ctx.el("button", "ref-btn ref-btn-sm", ctx.labelText("Show hidden (", "ಮರೆಮಾಡಿದವು (") + hiddenCount + ")");
      show.type = "button";
      show.addEventListener("click", function () {
        hiddenAlerts = {};
        saveHidden();
        refreshAlerts();
      });
      right.appendChild(show);
    }
    qhead.appendChild(right);
    host.appendChild(qhead);
    host.appendChild(ctx.el("p", "ref-sub", ctx.labelText(
      "Rule-based, no AI: fraud-signal blocks, Passport tampering, speed-limit trips, Shield flags and approvals about to expire. Hiding only affects this browser tab.",
      "ನಿಯಮ ಆಧಾರಿತ ಎಚ್ಚರಿಕೆಗಳು. ಮರೆಮಾಡುವುದು ಈ ಟ್ಯಾಬ್‌ಗೆ ಮಾತ್ರ."
    )));
    if (!visible.length) {
      host.appendChild(ctx.el("div", "ref-empty-card", ctx.labelText("No alerts. Run an attack in Shop Safe or Scam Lab to see one here.", "ಯಾವುದೇ ಎಚ್ಚರಿಕೆ ಇಲ್ಲ.")));
      return;
    }
    visible.forEach(function (a) {
      var card = ctx.el("div", "alert-card sev-" + a.severity);
      var left = ctx.el("div", "alert-main");
      var titleRow = ctx.el("div", "cell-row");
      titleRow.appendChild(ctx.el("span", "alert-title", a.title));
      titleRow.appendChild(statusPill(ctx, KIND_LABEL[a.kind] || a.kind, a.severity === "danger" ? "danger" : "warn"));
      if (a.simulated) {
        titleRow.appendChild(ctx.el("span", "tag-sim", "SIMULATED"));
      }
      left.appendChild(titleRow);
      if (a.payee_vpa) {
        var vec = ctx.el("div", "alert-vector");
        vec.appendChild(ctx.el("span", "vec-chip", "Agent"));
        vec.appendChild(ctx.el("span", "vec-arrow", "➔"));
        vec.appendChild(ctx.el("span", "vec-chip vec-bad", a.payee_vpa));
        left.appendChild(vec);
      }
      card.appendChild(left);
      var metrics = ctx.el("div", "alert-metrics");
      [
        [ctx.labelText("Time", "ಸಮಯ"), timeOnly(a.time)],
        [ctx.labelText("Amount", "ಮೊತ್ತ"), a.amount_paise ? ctx.formatInr(a.amount_paise) : "-"],
        [ctx.labelText("Decision", "ನಿರ್ಧಾರ"), a.index !== null && a.index !== undefined ? "#" + a.index : "-"]
      ].forEach(function (m) {
        var cell = ctx.el("div", "");
        cell.appendChild(ctx.el("span", "metric-label", m[0]));
        cell.appendChild(ctx.el("span", "metric-value", m[1]));
        metrics.appendChild(cell);
      });
      card.appendChild(metrics);
      var actions = ctx.el("div", "alert-actions");
      if (a.index !== null && a.index !== undefined) {
        var open = ctx.el("button", "ref-btn ref-btn-primary", ctx.labelText("Open decision", "ನಿರ್ಧಾರ ತೆರೆಯಿರಿ"));
        open.type = "button";
        open.addEventListener("click", function () {
          openDetail(a.index);
        });
        actions.appendChild(open);
      }
      if (a.kind === "approval_expiring") {
        actions.appendChild(linkBtn(ctx, ctx.labelText("Large payments", "ದೊಡ್ಡ ಪಾವತಿಗಳು"), "#watch/large"));
      }
      if (a.kind === "shield_flag") {
        actions.appendChild(linkBtn(ctx, "Shield", "#shield"));
      }
      var hide = ctx.el("button", "ref-btn ref-btn-ghost", ctx.labelText("Hide", "ಮರೆಮಾಡಿ"));
      hide.type = "button";
      hide.addEventListener("click", function () {
        hiddenAlerts[alertKey(a)] = 1;
        saveHidden();
        refreshAlerts();
      });
      actions.appendChild(hide);
      card.appendChild(actions);
      host.appendChild(card);
    });
  }

  // ---------- Map component: Leaflet (online) or SVG (offline fallback) ----------

  var KA_CENTER = [14.75, 76.2];
  var KA_ZOOM = 7;
  var TILES = {
    dark: {
      url: "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      attribution: "Tiles &copy; Esri",
      maxZoom: 16
    },
    street: {
      url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
      attribution: "&copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors",
      maxZoom: 19
    }
  };
  // Marker colours come from the design tokens (web/tokens.css); the literals are fallbacks.
  function cssVar(name, fallback) {
    try {
      var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
      return v || fallback;
    } catch (_e) {
      return fallback;
    }
  }
  var TONE_COLOR = {
    danger: cssVar("--danger", "#f25f5c"),
    ok: cssVar("--success", "#10b981"),
    warn: cssVar("--warning", "#f59e0b"),
    muted: cssVar("--text-faint", "#8597b5")
  };
  var SELECTED_STROKE = cssVar("--accent-strong", "#8be9f7");

  // Simplified Karnataka outline (lon, lat) for the offline map. Not an exact border.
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

  /* createMap(host, opts) -> controller
   * opts: { height, controls: bool, onOffline(), onSelect(id) }
   * points: [{ id, lat, lon, tone, radius, title, popup: () => Node }]
   */
  function createMap(host, opts) {
    var ctx = ctxFn();
    var api = { mode: "leaflet", base: "dark", points: [], selected: null };
    var frame = ctx.el("div", "lmap-frame");
    var note = ctx.el("div", "lmap-offline hidden");
    var canvas = ctx.el("div", "lmap");
    canvas.style.height = opts.height || "440px";
    var svgHost = ctx.el("div", "lmap-svg hidden");
    frame.appendChild(note);
    frame.appendChild(canvas);
    frame.appendChild(svgHost);
    host.appendChild(frame);

    var map = null;
    var tileLayer = null;
    var group = null;
    var markers = {};
    var tileTimer = null;

    function goOffline(reason) {
      if (api.mode === "svg") {
        return;
      }
      api.mode = "svg";
      if (tileTimer) {
        clearTimeout(tileTimer);
        tileTimer = null;
      }
      if (map) {
        map.remove();
        map = null;
      }
      canvas.classList.add("hidden");
      svgHost.classList.remove("hidden");
      ctx.clearNode(note);
      note.appendChild(ctx.el("span", "", ctx.labelText("Map tiles offline — showing offline map", "ನಕ್ಷೆ ಟೈಲ್‌ಗಳು ಆಫ್‌ಲೈನ್ — ಆಫ್‌ಲೈನ್ ನಕ್ಷೆ") + (reason ? " (" + reason + ")" : "")));
      var retry = ctx.el("button", "ref-btn ref-btn-sm", ctx.labelText("Retry online map", "ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ"));
      retry.type = "button";
      retry.addEventListener("click", function () {
        api.mode = "leaflet";
        note.classList.add("hidden");
        svgHost.classList.add("hidden");
        canvas.classList.remove("hidden");
        startLeaflet();
        api.setPoints(api.points);
      });
      note.appendChild(retry);
      note.classList.remove("hidden");
      drawSvg();
      if (opts.onOffline) {
        opts.onOffline();
      }
    }

    function watchTiles(layer) {
      var loaded = 0;
      var errors = 0;
      layer.on("tileload", function () {
        loaded++;
      });
      layer.on("tileerror", function () {
        errors++;
        if (!loaded && errors >= 3) {
          goOffline(ctx.labelText("tiles failed to load", "ಟೈಲ್ ಲೋಡ್ ಆಗಲಿಲ್ಲ"));
        }
      });
      if (tileTimer) {
        clearTimeout(tileTimer);
      }
      tileTimer = setTimeout(function () {
        tileTimer = null;
        if (!loaded && api.mode === "leaflet" && document.body.contains(canvas)) {
          goOffline(ctx.labelText("no tile response", "ಟೈಲ್ ಉತ್ತರ ಇಲ್ಲ"));
        }
      }, 9000);
    }

    function setTiles(base) {
      api.base = base;
      if (!map) {
        return;
      }
      if (tileLayer) {
        map.removeLayer(tileLayer);
      }
      var t = TILES[base] || TILES.dark;
      tileLayer = window.L.tileLayer(t.url, { attribution: t.attribution, maxZoom: t.maxZoom, crossOrigin: true });
      watchTiles(tileLayer);
      tileLayer.addTo(map);
      frame.classList.toggle("base-street", base === "street");
    }

    function startLeaflet() {
      if (!window.L) {
        goOffline(ctx.labelText("map library missing", "ನಕ್ಷೆ ಲೈಬ್ರರಿ ಇಲ್ಲ"));
        return;
      }
      map = window.L.map(canvas, {
        center: KA_CENTER,
        zoom: opts.zoom || KA_ZOOM,
        zoomControl: false,
        attributionControl: true,
        scrollWheelZoom: opts.controls !== false,
        preferCanvas: false
      });
      map.attributionControl.setPrefix("<a href=\"https://leafletjs.com\">Leaflet</a>");
      setTiles(api.base);
      group = window.L.layerGroup().addTo(map);
      setTimeout(function () {
        if (map) {
          map.invalidateSize();
        }
      }, 60);
    }

    function drawLeafletPoints() {
      if (!map || !group) {
        return;
      }
      group.clearLayers();
      markers = {};
      api.points.forEach(function (p) {
        var color = TONE_COLOR[p.tone] || TONE_COLOR.muted;
        var m = window.L.circleMarker([p.lat, p.lon], {
          radius: p.radius,
          color: color,
          weight: api.selected === p.id ? 3 : 1.5,
          fillColor: color,
          fillOpacity: 0.55,
          className: "lmarker"
        });
        if (p.title) {
          m.bindTooltip(p.title, { direction: "top", offset: [0, -p.radius] });
        }
        if (p.popup) {
          m.bindPopup(function () {
            return p.popup();
          }, { className: "lpopup", maxWidth: 280 });
        }
        m.on("click", function () {
          api.select(p.id, false);
        });
        m.addTo(group);
        markers[p.id] = m;
      });
    }

    function drawSvg() {
      ctx.clearNode(svgHost);
      var svg = svgEl("svg", { viewBox: "0 0 520 740", role: "img", "aria-label": "Offline simplified map of Karnataka with simulated payment locations", class: "map-svg" });
      var d = OUTLINE.map(function (pt, i) {
        var xy = px(pt[0], pt[1]);
        return (i ? "L" : "M") + xy[0] + " " + xy[1];
      }).join(" ") + " Z";
      svg.appendChild(svgEl("path", { d: d, class: "map-land" }));
      api.points.forEach(function (p) {
        var xy = px(p.lon, p.lat);
        var color = TONE_COLOR[p.tone] || TONE_COLOR.muted;
        var c = svgEl("circle", {
          cx: xy[0], cy: xy[1], r: p.radius * 1.1,
          fill: color, "fill-opacity": 0.6, stroke: api.selected === p.id ? SELECTED_STROKE : color,
          "stroke-width": api.selected === p.id ? 4 : 1.5, class: "svg-marker", tabindex: 0
        });
        var t = svgEl("title", {});
        t.textContent = p.title || "";
        c.appendChild(t);
        c.addEventListener("click", function () {
          api.select(p.id, false);
        });
        svg.appendChild(c);
      });
      (opts.labels || []).forEach(function (l) {
        var xy = px(l.lon, l.lat);
        var text = svgEl("text", { x: xy[0] + 10, y: xy[1] - 8, class: "map-label" });
        text.textContent = l.text;
        svg.appendChild(text);
      });
      svgHost.appendChild(svg);
      if (opts.svgFoot) {
        svgHost.appendChild(ctx.el("p", "muted section-note", opts.svgFoot));
      }
    }

    api.setPoints = function (points) {
      api.points = points;
      if (api.mode === "leaflet") {
        drawLeafletPoints();
      } else {
        drawSvg();
      }
    };
    api.select = function (id, fly) {
      api.selected = id;
      if (api.mode === "leaflet") {
        Object.keys(markers).forEach(function (k) {
          markers[k].setStyle({ weight: String(k) === String(id) ? 3 : 1.5 });
        });
        var m = markers[id];
        if (m && fly && map) {
          map.flyTo(m.getLatLng(), Math.max(map.getZoom(), 9), { duration: 0.6 });
          setTimeout(function () {
            if (markers[id]) {
              markers[id].openPopup();
            }
          }, 650);
        }
      } else {
        drawSvg();
      }
      if (opts.onSelect) {
        opts.onSelect(id);
      }
    };
    api.fit = function () {
      if (!map || !api.points.length) {
        return;
      }
      var b = window.L.latLngBounds(api.points.map(function (p) {
        return [p.lat, p.lon];
      }));
      map.fitBounds(b, { padding: [40, 40], maxZoom: 10 });
    };
    api.recenter = function () {
      if (map) {
        map.setView(KA_CENTER, KA_ZOOM);
      }
    };
    api.zoomIn = function () {
      if (map) {
        map.zoomIn();
      }
    };
    api.zoomOut = function () {
      if (map) {
        map.zoomOut();
      }
    };
    api.setBase = function (b) {
      setTiles(b);
    };
    api.invalidate = function () {
      if (map) {
        map.invalidateSize();
      }
    };
    api.destroy = function () {
      if (tileTimer) {
        clearTimeout(tileTimer);
      }
      if (map) {
        map.remove();
        map = null;
      }
    };
    api.frame = frame;

    startLeaflet();
    return api;
  }

  function markerRadius(amountPaise) {
    return Math.max(6, Math.min(20, 5 + Math.sqrt((Number(amountPaise) || 0) / 100) / 6));
  }

  // Spread several decisions in the same simulated city on a small golden-angle spiral.
  function jitter(lat, lon, k) {
    if (!k) {
      return [lat, lon];
    }
    var r = 0.05 * Math.sqrt(k);
    var a = k * 2.39996;
    return [lat + r * Math.sin(a), lon + r * Math.cos(a)];
  }

  // ---------- Map sub-tab (reference: payment-map + real map component) ----------

  var activeMap = null;
  var mapTimer = null;

  function renderMap(panelNode, ctx) {
    if (activeMap) {
      activeMap.destroy();
      activeMap = null;
    }
    if (mapTimer) {
      clearInterval(mapTimer);
      mapTimer = null;
    }
    var st = {
      entries: [],
      last: -1,
      coords: {},
      verdict: { AUTHORIZED: true, BLOCKED: true, PENDING_APPROVAL: true },
      origin: "ALL",
      agent: "ALL",
      q: "",
      selected: null,
      base: "dark"
    };

    panelNode.appendChild(pageHead(
      ctx,
      ctx.labelText("PAYMENT GEOGRAPHY · SIMULATED LOCATIONS", "ಪಾವತಿ ಭೂಗೋಳ · ಕಾಲ್ಪನಿಕ"),
      ctx.labelText("Live payment map", "ನೇರ ಪಾವತಿ ನಕ್ಷೆ"),
      ctx.labelText("Each gateway decision that carries a simulated city, coloured by verdict and sized by amount.", "ಪ್ರತಿ ನಿರ್ಧಾರ, ತೀರ್ಪಿನ ಬಣ್ಣ, ಮೊತ್ತದ ಗಾತ್ರ."),
      [linkBtn(ctx, ctx.labelText("Simulate traffic", "ಟ್ರಾಫಿಕ್ ಅನುಕರಣೆ"), "#scamlab/simulate", true), linkBtn(ctx, ctx.labelText("Alert queue", "ಎಚ್ಚರಿಕೆಗಳು"), "#watch")]
    ));
    panelNode.appendChild(ctx.el("p", "sim-banner", ctx.labelText(SIM_NOTE_EN, SIM_NOTE_KN)));

    // global filter bar
    var bar = ctx.el("div", "ref-filterbar");
    bar.appendChild(ctx.el("span", "ref-filter-label", ctx.labelText("Verdict:", "ತೀರ್ಪು:")));
    var chips = ctx.el("div", "cell-row");
    var verdictButtons = {};
    [["AUTHORIZED", "Authorized", "ok"], ["BLOCKED", "Blocked", "danger"], ["PENDING_APPROVAL", "Pending", "warn"]].forEach(function (v) {
      var b = ctx.el("button", "ref-chip tone-" + v[2] + " active", v[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", "true");
      b.addEventListener("click", function () {
        st.verdict[v[0]] = !st.verdict[v[0]];
        b.classList.toggle("active", st.verdict[v[0]]);
        b.setAttribute("aria-pressed", st.verdict[v[0]] ? "true" : "false");
        redraw();
      });
      verdictButtons[v[0]] = b;
      chips.appendChild(b);
    });
    bar.appendChild(chips);
    var sels = ctx.el("div", "ref-filter-selects");
    var originFilter = selectBox(ctx, "Origin", [["ALL", "Real + simulated"], ["SIM", "Simulated traffic"], ["REAL", "Real runs"]], "ALL", function (v) {
      st.origin = v;
      redraw();
    });
    var agentFilter = selectBox(ctx, "Agent mode", [["ALL", "All agent modes"], ["scripted", "Scripted"], ["naive-llm", "Granite naive"], ["isolated-llm", "Granite isolated"], ["unknown", "Other (CLI / MCP)"]], "ALL", function (v) {
      st.agent = v;
      redraw();
    });
    sels.appendChild(originFilter);
    sels.appendChild(agentFilter);
    bar.appendChild(sels);
    panelNode.appendChild(bar);

    // 3 columns: layers | map | inspector + list
    var layout = ctx.el("div", "map-layout");
    var colLeft = ctx.el("div", "ref-panel map-col-layers");
    var colMid = ctx.el("div", "ref-panel map-col-canvas");
    var colRight = ctx.el("div", "map-col-side");
    layout.appendChild(colLeft);
    layout.appendChild(colMid);
    layout.appendChild(colRight);
    panelNode.appendChild(layout);

    // left: base layers + legend + counts
    colLeft.appendChild(ctx.el("div", "ref-eyebrow", ctx.labelText("MAP LAYERS", "ನಕ್ಷೆ ಪದರಗಳು")));
    var baseBtns = {};
    [["dark", ctx.labelText("Dark", "ಗಾಢ")], ["street", ctx.labelText("Street", "ರಸ್ತೆ")]].forEach(function (b) {
      var row = ctx.el("button", "layer-row" + (b[0] === st.base ? " active" : ""));
      row.type = "button";
      row.appendChild(ctx.el("span", "", b[1]));
      var tag = ctx.el("span", "layer-state", b[0] === st.base ? "ON" : "OFF");
      row.appendChild(tag);
      row.addEventListener("click", function () {
        st.base = b[0];
        Object.keys(baseBtns).forEach(function (k) {
          baseBtns[k].row.classList.toggle("active", k === st.base);
          baseBtns[k].tag.textContent = k === st.base ? "ON" : "OFF";
        });
        if (activeMap) {
          activeMap.setBase(st.base);
        }
      });
      baseBtns[b[0]] = { row: row, tag: tag };
      colLeft.appendChild(row);
    });
    colLeft.appendChild(ctx.el("div", "ref-eyebrow", ctx.labelText("LEGEND", "ಸೂಚಿ")));
    var legend = ctx.el("div", "map-legend-list");
    [["ok", "Authorized"], ["danger", "Blocked"], ["warn", "Pending approval"]].forEach(function (l) {
      legend.appendChild(ctx.el("span", "legend-dot legend-" + l[0], l[1]));
    });
    legend.appendChild(ctx.el("span", "muted small", ctx.labelText("Circle size = amount", "ವೃತ್ತದ ಗಾತ್ರ = ಮೊತ್ತ")));
    colLeft.appendChild(legend);
    var counts = ctx.el("div", "map-counts");
    colLeft.appendChild(counts);

    // middle: top bar + map + controls + bottom status
    var topBar = ctx.el("div", "map-topbar");
    var rendered = ctx.el("span", "map-rendered", "");
    topBar.appendChild(rendered);
    var ctrls = ctx.el("div", "map-ctrls");
    [["+", "Zoom in", function () {
      activeMap.zoomIn();
    }], ["−", "Zoom out", function () {
      activeMap.zoomOut();
    }], ["⤢", "Fit to markers", function () {
      activeMap.fit();
    }], ["⌂", "Recenter Karnataka", function () {
      activeMap.recenter();
    }]].forEach(function (c) {
      var b = ctx.el("button", "map-ctrl", c[0]);
      b.type = "button";
      b.title = c[1];
      b.setAttribute("aria-label", c[1]);
      b.addEventListener("click", function () {
        if (activeMap) {
          c[2]();
        }
      });
      ctrls.appendChild(b);
    });
    topBar.appendChild(ctrls);
    colMid.appendChild(topBar);
    var mapHost = ctx.el("div", "");
    colMid.appendChild(mapHost);
    var emptyMap = ctx.el("div", "map-empty hidden");
    var simulateLabel = ctx.labelText("Simulate traffic now", "ಈಗ ಟ್ರಾಫಿಕ್ ಅನುಕರಿಸಿ");
    var simulateBtn = ctx.el("button", "ref-btn ref-btn-primary", simulateLabel);
    simulateBtn.type = "button";
    var simulateStatus = ctx.el("p", "map-empty-status");
    simulateStatus.setAttribute("role", "status");
    emptyMap.appendChild(simulateBtn);
    emptyMap.appendChild(simulateStatus);
    var foot = ctx.el("div", "map-foot", "");
    colMid.appendChild(foot);

    // right: inspector + searchable list
    var inspector = ctx.el("div", "ref-panel map-inspector");
    colRight.appendChild(inspector);
    var listBox = ctx.el("div", "ref-panel map-listbox");
    listBox.appendChild(ctx.el("div", "ref-eyebrow", ctx.labelText("MARKERS", "ಗುರುತುಗಳು")));
    listBox.appendChild(searchBox(ctx, ctx.labelText("Search city, payee, #…", "ಹುಡುಕಿ…"), "", function (v) {
      st.q = v;
      drawList();
    }));
    var list = ctx.el("div", "map-side-list");
    listBox.appendChild(list);
    colRight.appendChild(listBox);

    function filtered() {
      var perCity = {};
      return st.entries.filter(function (e) {
        if (!e.city || !st.coords[e.city]) {
          return false;
        }
        var vkey = e.verdict === "AUTHORIZED" || e.verdict === "BLOCKED" ? e.verdict : "PENDING_APPROVAL";
        if (!st.verdict[vkey]) {
          return false;
        }
        if (st.origin === "SIM" && !e.simulated) {
          return false;
        }
        if (st.origin === "REAL" && e.simulated) {
          return false;
        }
        if (st.agent !== "ALL") {
          if (st.agent === "unknown" ? Boolean(e.agent) : e.agent !== st.agent) {
            return false;
          }
        }
        return true;
      }).map(function (e) {
        var k = perCity[e.city] || 0;
        perCity[e.city] = k + 1;
        var c = st.coords[e.city];
        var ll = jitter(c[0], c[1], k);
        return { e: e, lat: ll[0], lon: ll[1] };
      });
    }

    function popupNode(e) {
      var box = ctx.el("div", "lpop");
      var top = ctx.el("div", "cell-row");
      top.appendChild(statusPill(ctx, verdictLabel(e.verdict), verdictTone(e.verdict)));
      top.appendChild(ctx.el("span", "tag-sim", ctx.labelText("SIMULATED location", "ಕಾಲ್ಪನಿಕ ಸ್ಥಳ")));
      box.appendChild(top);
      box.appendChild(ctx.el("div", "lpop-amount", ctx.formatInr(e.amount_paise)));
      box.appendChild(ctx.el("div", "lpop-line", "#" + e.index + " · " + e.merchant_id + " → " + e.payee_vpa));
      box.appendChild(ctx.el("div", "lpop-line muted", e.city + " · " + timeOnly(e.time)));
      if (e.failed && e.failed.length) {
        var ul = ctx.el("ul", "lpop-failed");
        e.failed.forEach(function (f) {
          ul.appendChild(ctx.el("li", "", f.check));
        });
        box.appendChild(ul);
      }
      var b = ctx.el("button", "ref-btn ref-btn-primary ref-btn-sm", ctx.labelText("Open decision", "ನಿರ್ಧಾರ ತೆರೆಯಿರಿ"));
      b.type = "button";
      b.addEventListener("click", function () {
        openDetail(e.index);
      });
      box.appendChild(b);
      return box;
    }

    function drawInspector() {
      ctx.clearNode(inspector);
      inspector.appendChild(ctx.el("div", "ref-eyebrow", ctx.labelText("DECISION INSPECTOR", "ನಿರ್ಧಾರ ಪರಿಶೀಲಕ")));
      var e = st.entries.filter(function (x) {
        return x.index === st.selected;
      })[0];
      if (!e) {
        inspector.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("Select a marker or a row below to inspect a decision.", "ಪರಿಶೀಲಿಸಲು ಗುರುತನ್ನು ಆರಿಸಿ.")));
        return;
      }
      var top = ctx.el("div", "cell-row");
      top.appendChild(ctx.el("span", "insp-id", "#" + e.index));
      top.appendChild(statusPill(ctx, verdictLabel(e.verdict), verdictTone(e.verdict)));
      inspector.appendChild(top);
      inspector.appendChild(ctx.el("div", "insp-amount", ctx.formatInr(e.amount_paise)));
      var kv = ctx.el("dl", "kv-list");
      [
        ["Shop", e.merchant_id],
        ["Payee", e.payee_vpa],
        ["City", e.city + " (simulated)"],
        ["Agent", e.agent || "-"],
        ["Source", e.source || "-"],
        ["Time", ctx.formatDateTime(e.time)],
        ["Failed checks", (e.failed || []).length ? (e.failed || []).map(function (f) {
          return f.check;
        }).join(", ") : "none"]
      ].forEach(function (p) {
        kv.appendChild(ctx.el("dt", "", p[0]));
        kv.appendChild(ctx.el("dd", "", String(p[1])));
      });
      inspector.appendChild(kv);
      var acts = ctx.el("div", "cell-row");
      var open = ctx.el("button", "ref-btn ref-btn-primary ref-btn-sm", ctx.labelText("Open decision", "ನಿರ್ಧಾರ ತೆರೆಯಿರಿ"));
      open.type = "button";
      open.addEventListener("click", function () {
        openDetail(e.index);
      });
      acts.appendChild(open);
      var zoom = ctx.el("button", "ref-btn ref-btn-sm", ctx.labelText("Zoom here", "ಇಲ್ಲಿ ಜೂಮ್"));
      zoom.type = "button";
      zoom.addEventListener("click", function () {
        if (activeMap) {
          activeMap.select(e.index, true);
        }
      });
      acts.appendChild(zoom);
      inspector.appendChild(acts);
    }

    function drawList() {
      ctx.clearNode(list);
      var q = st.q.trim().toLowerCase();
      var items = filtered().slice().reverse().filter(function (p) {
        if (!q) {
          return true;
        }
        var e = p.e;
        return ["#" + e.index, e.city, e.payee_vpa, e.merchant_id, e.verdict].join(" ").toLowerCase().indexOf(q) !== -1;
      });
      if (!items.length) {
        list.appendChild(ctx.el("p", "ref-empty-inline", st.entries.length
          ? ctx.labelText("No markers match.", "ಹೊಂದುವ ಗುರುತುಗಳಿಲ್ಲ.")
          : ctx.labelText("No located payments yet. Scam Lab → Simulate traffic adds simulated cities.", "ಇನ್ನೂ ಇಲ್ಲ. ಸ್ಕ್ಯಾಮ್ ಲ್ಯಾಬ್ → ಟ್ರಾಫಿಕ್ ಅನುಕರಣೆ ಬಳಸಿ.")));
        return;
      }
      items.slice(0, 200).forEach(function (p) {
        var e = p.e;
        var row = ctx.el("button", "map-side-row" + (st.selected === e.index ? " active" : ""));
        row.type = "button";
        row.setAttribute("data-index", String(e.index));
        var dot = ctx.el("span", "side-dot tone-" + verdictTone(e.verdict));
        row.appendChild(dot);
        row.appendChild(stack(ctx, e.city + " · " + ctx.formatInr(e.amount_paise), "#" + e.index + " · " + e.payee_vpa));
        row.addEventListener("click", function () {
          if (activeMap) {
            activeMap.select(e.index, true);
          }
        });
        list.appendChild(row);
      });
    }

    function redraw() {
      var pts = filtered();
      emptyMap.classList.toggle("hidden", pts.length > 0);
      rendered.textContent = pts.length + ctx.labelText(" markers rendered", " ಗುರುತುಗಳು");
      var located = st.entries.filter(function (e) {
        return e.city && st.coords[e.city];
      }).length;
      ctx.clearNode(counts);
      [
        [ctx.labelText("Decisions", "ನಿರ್ಧಾರಗಳು"), st.entries.length],
        [ctx.labelText("With simulated city", "ಕಾಲ್ಪನಿಕ ಊರು"), located],
        [ctx.labelText("No location (not shown)", "ಸ್ಥಳ ಇಲ್ಲ"), st.entries.length - located]
      ].forEach(function (c) {
        var row = ctx.el("div", "count-row");
        row.appendChild(ctx.el("span", "", c[0]));
        row.appendChild(ctx.el("span", "mono", String(c[1])));
        counts.appendChild(row);
      });
      ctrls.classList.toggle("hidden", Boolean(activeMap && activeMap.mode === "svg"));
      foot.textContent = (activeMap && activeMap.mode === "svg"
        ? ctx.labelText("Offline map: simplified outline, not an exact border.", "ಆಫ್‌ಲೈನ್ ನಕ್ಷೆ: ಸರಳೀಕೃತ ರೇಖೆ.")
        : ctx.labelText("Base layer: ", "ಮೂಲ ಪದರ: ") + (st.base === "dark" ? "Esri World Dark Gray" : "OpenStreetMap")) +
        " · " + ctx.labelText("Deterministic gateway: locations never affect a decision.", "ಸ್ಥಳಗಳು ನಿರ್ಧಾರವನ್ನು ಬದಲಿಸುವುದಿಲ್ಲ.");
      if (activeMap) {
        activeMap.setPoints(pts.map(function (p) {
          var e = p.e;
          return {
            id: e.index,
            lat: p.lat,
            lon: p.lon,
            tone: verdictTone(e.verdict),
            radius: markerRadius(e.amount_paise),
            title: "#" + e.index + " · " + ctx.formatInr(e.amount_paise) + " · " + verdictLabel(e.verdict) + " · " + e.city + " (simulated)",
            popup: function () {
              return popupNode(e);
            }
          };
        }));
      }
      drawList();
      drawInspector();
    }

    var controller = createMap(mapHost, {
      height: "460px",
      onSelect: function (id) {
        st.selected = id;
        drawInspector();
        Array.prototype.forEach.call(list.children, function (r) {
          var on = r.getAttribute && r.getAttribute("data-index") === String(id);
          r.classList.toggle("active", Boolean(on));
          if (on && r.scrollIntoView) {
            r.scrollIntoView({ block: "nearest" });
          }
        });
      },
      onOffline: function () {
        redraw();
      },
      svgFoot: ctx.labelText("Simplified outline, not an exact border.", "ಸರಳೀಕೃತ ರೇಖೆ.")
    });
    activeMap = controller;
    controller.frame.appendChild(emptyMap);

    simulateBtn.addEventListener("click", async function () {
      simulateBtn.disabled = true;
      simulateBtn.textContent = ctx.labelText("Simulating…", "ಅನುಕರಿಸಲಾಗುತ್ತಿದೆ…");
      simulateStatus.textContent = "";
      try {
        await ctx.apiCall("POST", "/demo/simulate", { count: 5, scenario: "mixed", agent: "scripted" }, true);
        if (activeMap !== controller || !document.body.contains(mapHost)) return;

        // These filters can hide every simulated marker, even after a successful batch.
        st.origin = originFilter.value = "ALL";
        st.agent = agentFilter.value = "ALL";
        Object.keys(verdictButtons).forEach(function (verdict) {
          st.verdict[verdict] = true;
          verdictButtons[verdict].classList.add("active");
          verdictButtons[verdict].setAttribute("aria-pressed", "true");
        });
        await load(false, true);
        if (activeMap === controller && !filtered().length) {
          simulateStatus.textContent = ctx.labelText("No markers returned. Try again.", "ಗುರುತುಗಳು ಸಿಗಲಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.");
        }
      } catch (err) {
        if (err.message !== "PIN_REQUIRED" && err.message !== "UNAUTHORIZED") {
          simulateStatus.textContent = err.message;
        }
      } finally {
        simulateBtn.disabled = false;
        simulateBtn.textContent = simulateLabel;
      }
    });

    async function load(initial, fit) {
      try {
        if (initial) {
          var m = await ctx.apiCall("GET", "/demo/map", undefined, false);
          m.cities.forEach(function (c) {
            st.coords[c.city] = [c.lat, c.lon];
          });
        }
        var f = await ctx.apiCall("GET", "/demo/feed?after=" + st.last, undefined, false);
        if (activeMap !== controller || !document.body.contains(mapHost)) return;
        var fresh = (f.entries || []).filter(function (e) {
          return e.index > st.last;
        });
        if (fresh.length || initial || fit) {
          st.entries = st.entries.concat(fresh);
          st.last = Math.max(st.last, f.last_index);
          redraw();
          if ((initial || fit) && filtered().length) {
            controller.fit();
          }
        }
      } catch (err) {
        if (initial) {
          ctx.clearNode(mapHost);
          mapHost.appendChild(ctx.el("p", "muted", err.message));
        }
      }
    }
    load(true);
    mapTimer = setInterval(function () {
      if (!document.body.contains(panelNode) || panelNode.classList.contains("hidden")) {
        clearInterval(mapTimer);
        mapTimer = null;
        if (activeMap && !document.body.contains(panelNode)) {
          activeMap.destroy();
          activeMap = null;
        }
        return;
      }
      load(false);
    }, 5000);
  }

  // ---------- Overview sub-tab (reference: admin command center) ----------

  var overviewMap = null;

  function renderOverview(panelNode, ctx) {
    if (overviewMap) {
      overviewMap.destroy();
      overviewMap = null;
    }
    panelNode.appendChild(pageHead(
      ctx,
      ctx.labelText("COMMAND CENTER · REAL-TIME TRIAGE", "ಕಮಾಂಡ್ ಸೆಂಟರ್"),
      ctx.labelText("Security command center", "ಭದ್ರತಾ ಕಮಾಂಡ್ ಸೆಂಟರ್"),
      ctx.labelText("Real gateway decisions from the Black Box. Simulated traffic is always labelled.", "ಬ್ಲ್ಯಾಕ್ ಬಾಕ್ಸ್‌ನ ನಿಜವಾದ ನಿರ್ಧಾರಗಳು."),
      [livePill(ctx, ctx.labelText("Live gateway", "ನೇರ ಗೇಟ್‌ವೇ")), linkBtn(ctx, ctx.labelText("Simulate traffic", "ಟ್ರಾಫಿಕ್ ಅನುಕರಣೆ"), "#scamlab/simulate", true), linkBtn(ctx, ctx.labelText("Live map", "ನೇರ ನಕ್ಷೆ"), "#watch/map")]
    ));
    var banner = ctx.el("div", "cc-banner");
    var bhead = ctx.el("div", "cc-banner-head");
    var bt = ctx.el("div", "");
    bt.appendChild(ctx.el("span", "ref-eyebrow", ctx.labelText("GATEWAY TELEMETRY · 13 DETERMINISTIC CHECKS", "ಗೇಟ್‌ವೇ ಟೆಲಿಮೆಟ್ರಿ")));
    bt.appendChild(ctx.el("h4", "cc-banner-title", ctx.labelText("Dwarapala real-time decision desk", "ದ್ವಾರಪಾಲ ನೇರ ನಿರ್ಧಾರ ಡೆಸ್ಕ್")));
    bhead.appendChild(bt);
    var chain = ctx.el("span", "status-pill tone-muted", "…");
    bhead.appendChild(chain);
    banner.appendChild(bhead);
    var kpis = ctx.el("div", "");
    banner.appendChild(kpis);
    panelNode.appendChild(banner);
    var metrics = ctx.el("div", "");
    panelNode.appendChild(metrics);

    var row1 = ctx.el("div", "ref-row ref-row-wide");
    var mapP = panel(ctx, ctx.labelText("Payment map preview", "ಪಾವತಿ ನಕ್ಷೆ"), ctx.labelText("Full map", "ಪೂರ್ಣ ನಕ್ಷೆ"), "#watch/map");
    var alertP = panel(ctx, ctx.labelText("Live alert stream", "ನೇರ ಎಚ್ಚರಿಕೆಗಳು"), ctx.labelText("Alert queue", "ಎಚ್ಚರಿಕೆ ಸರತಿ"), function () {
      window.location.hash = "#watch";
      setTimeout(function () {
        setFilter("alerts");
      }, 50);
    });
    row1.appendChild(mapP.node);
    row1.appendChild(alertP.node);
    panelNode.appendChild(row1);
    var mapNote = ctx.el("p", "ref-sub", ctx.labelText(SIM_NOTE_EN, SIM_NOTE_KN));
    var mapHost = ctx.el("div", "");
    mapP.body.appendChild(mapHost);
    mapP.body.appendChild(mapNote);

    var row2 = ctx.el("div", "ref-row");
    var mandP = panel(ctx, ctx.labelText("Mandates & budgets", "ಅನುಮತಿ ಮತ್ತು ಬಜೆಟ್"), ctx.labelText("Ask", "ಕೇಳಿ"), "#ask");
    var payeeP = panel(ctx, ctx.labelText("Repeatedly blocked payees", "ಪದೇ ಪದೇ ತಡೆದ ಪಾವತಿದಾರರು"), ctx.labelText("Patterns", "ಮಾದರಿಗಳು"), "#scamlab/patterns");
    row2.appendChild(mandP.node);
    row2.appendChild(payeeP.node);
    panelNode.appendChild(row2);

    var row3 = ctx.el("div", "ref-row");
    var cityP = panel(ctx, ctx.labelText("Decisions by city (simulated)", "ಊರಿನ ಪ್ರಕಾರ (ಕಾಲ್ಪನಿಕ)"), null, null);
    var integP = panel(ctx, ctx.labelText("Integrations", "ಸಂಯೋಜನೆಗಳು"), ctx.labelText("System status", "ಸಿಸ್ಟಂ ಸ್ಥಿತಿ"), "#settings/status");
    row3.appendChild(cityP.node);
    row3.appendChild(integP.node);
    panelNode.appendChild(row3);

    overviewMap = createMap(mapHost, { height: "280px", zoom: 6, controls: false });

    async function load() {
      var o;
      var feed;
      var alerts;
      var cmap;
      try {
        var res = await Promise.all([
          ctx.apiCall("GET", "/demo/overview", undefined, false),
          ctx.apiCall("GET", "/demo/feed?after=-1", undefined, false),
          ctx.apiCall("GET", "/demo/alerts", undefined, false),
          ctx.apiCall("GET", "/demo/map", undefined, false)
        ]);
        o = res[0];
        feed = res[1].entries || [];
        alerts = res[2];
        cmap = res[3];
      } catch (err) {
        ctx.clearNode(kpis);
        kpis.appendChild(ctx.el("p", "muted", err.message));
        return;
      }
      var t = o.totals || {
        decisions: feed.length,
        authorized: feed.filter(function (e) {
          return e.verdict === "AUTHORIZED";
        }).length,
        blocked: feed.filter(function (e) {
          return e.verdict === "BLOCKED";
        }).length,
        pending: 0,
        blocked_amount_paise: feed.reduce(function (s, e) {
          return s + (e.verdict === "BLOCKED" ? e.amount_paise : 0);
        }, 0),
        simulated: feed.filter(function (e) {
          return e.simulated;
        }).length
      };
      chain.className = "status-pill tone-" + (o.chain.ok ? "ok" : "danger");
      chain.textContent = o.chain.ok ? ctx.labelText("Black Box intact · ", "ಬ್ಲ್ಯಾಕ್ ಬಾಕ್ಸ್ ಸರಿ · ") + o.chain.count : ctx.labelText("Black Box TAMPERED at #", "ಬದಲಾಗಿದೆ #") + o.chain.first_bad_index;
      var rate = t.decisions ? ((t.blocked * 100) / t.decisions).toFixed(1) + "%" : "—";
      ctx.clearNode(kpis);
      kpis.appendChild(kpiStrip(ctx, [
        { label: ctx.labelText("Total decisions", "ಒಟ್ಟು ನಿರ್ಧಾರಗಳು"), value: t.decisions, sub: ctx.labelText("Every request judged", "ಪ್ರತಿ ವಿನಂತಿ"), href: "#watch" },
        { label: ctx.labelText("Authorized", "ಅನುಮತಿ"), value: t.authorized, sub: ctx.labelText("All 13 checks passed", "13 ಪರಿಶೀಲನೆ ಪಾಸ್"), tone: "ok" },
        { label: ctx.labelText("Blocked", "ತಡೆ"), value: t.blocked, sub: ctx.labelText("Failed closed", "ಮುಚ್ಚಿದ ವಿಫಲತೆ"), tone: "danger" },
        { label: ctx.labelText("Block rate", "ತಡೆ ದರ"), value: rate, sub: ctx.labelText("Of all decisions", "ಎಲ್ಲಾ ನಿರ್ಧಾರಗಳಲ್ಲಿ"), tone: "gold" },
        { label: ctx.labelText("Amount protected", "ರಕ್ಷಿತ ಮೊತ್ತ"), value: ctx.formatInr(t.blocked_amount_paise), sub: ctx.labelText("Stopped before debit (sandbox)", "ಪಾವತಿಗೆ ಮೊದಲೇ ತಡೆ"), tone: "ok" },
        { label: ctx.labelText("Active alerts", "ಸಕ್ರಿಯ ಎಚ್ಚರಿಕೆ"), value: alerts.count, sub: ctx.labelText("Triage queue", "ಪರಿಶೀಲನಾ ಸರತಿ"), tone: "warn", onClick: function () {
          window.location.hash = "#watch";
          setTimeout(function () {
            setFilter("alerts");
          }, 50);
        } }
      ], "kpi-6"));

      var sb = o.scoreboard;
      var activeMandates = o.mandates.filter(function (m) {
        return m.active;
      }).length;
      ctx.clearNode(metrics);
      metrics.appendChild(kpiStrip(ctx, [
        { label: ctx.labelText("Attacks blocked", "ದಾಳಿ ತಡೆ"), value: sb.attacks_blocked + " / " + sb.attacks_tried, sub: ctx.labelText("Demo scoreboard", "ಸ್ಕೋರ್‌ಬೋರ್ಡ್") },
        { label: ctx.labelText("Paid without guard", "ಗಾರ್ಡ್ ಇಲ್ಲದೆ ಪಾವತಿ"), value: sb.attacks_paid_without_guard, sub: ctx.labelText("Guard-off comparison", "ಹೋಲಿಕೆ"), tone: sb.attacks_paid_without_guard ? "danger" : "" },
        { label: ctx.labelText("Approvals waiting", "ಅನುಮೋದನೆ ಬಾಕಿ"), value: o.approvals.pending, sub: o.approvals.expiring_soon ? o.approvals.expiring_soon + ctx.labelText(" expiring soon", " ಶೀಘ್ರ ಅವಧಿ") : ctx.labelText("Family approval", "ಕುಟುಂಬ ಅನುಮೋದನೆ"), tone: o.approvals.pending ? "warn" : "", href: "#watch/large" },
        { label: ctx.labelText("Active mandates", "ಸಕ್ರಿಯ ಅನುಮತಿ"), value: activeMandates, sub: o.mandates.length + ctx.labelText(" created", " ರಚಿತ"), href: "#ask" },
        { label: ctx.labelText("Simulated", "ಕಾಲ್ಪನಿಕ"), value: t.simulated, sub: ctx.labelText("Labelled traffic", "ಗುರುತಿಸಿದ ಟ್ರಾಫಿಕ್") },
        { label: ctx.labelText("Real runs", "ನಿಜ ರನ್"), value: t.decisions - t.simulated, sub: ctx.labelText("Shop / Lab / agents", "ಶಾಪ್ / ಲ್ಯಾಬ್") },
        { label: ctx.labelText("Pending", "ಬಾಕಿ"), value: t.pending, sub: ctx.labelText("Awaiting approval", "ಅನುಮೋದನೆಗೆ") },
        { label: ctx.labelText("Black Box", "ಬ್ಲ್ಯಾಕ್ ಬಾಕ್ಸ್"), value: o.chain.count, sub: o.chain.ok ? ctx.labelText("Chain intact", "ಸರಿ") : ctx.labelText("TAMPERED", "ಬದಲಾಗಿದೆ"), tone: o.chain.ok ? "ok" : "danger", href: "#blackbox" }
      ], "kpi-8 kpi-compact"));

      // map preview: one circle per simulated city
      overviewMap.setPoints(cmap.cities.filter(function (c) {
        return c.authorized + c.blocked + c.pending > 0;
      }).map(function (c) {
        var n = c.authorized + c.blocked + c.pending;
        var tone = c.blocked >= c.authorized + c.pending ? "danger" : c.pending > c.authorized ? "warn" : "ok";
        return {
          id: c.city,
          lat: c.lat,
          lon: c.lon,
          tone: tone,
          radius: Math.min(22, 7 + Math.sqrt(n) * 3),
          title: c.city + " (simulated): " + c.authorized + " authorized, " + c.blocked + " blocked, " + c.pending + " pending"
        };
      }));

      // alert stream
      ctx.clearNode(alertP.body);
      if (!alerts.alerts.length) {
        alertP.body.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("No alerts yet.", "ಇನ್ನೂ ಎಚ್ಚರಿಕೆ ಇಲ್ಲ.")));
      }
      alerts.alerts.slice(0, 5).forEach(function (a) {
        var item = ctx.el(a.index !== null && a.index !== undefined ? "button" : "div", "stream-item");
        if (item.tagName === "BUTTON") {
          item.type = "button";
          item.addEventListener("click", function () {
            openDetail(a.index);
          });
        }
        var top = ctx.el("div", "stream-top");
        top.appendChild(ctx.el("span", "mono muted", timeOnly(a.time)));
        top.appendChild(statusPill(ctx, a.amount_paise ? ctx.formatInr(a.amount_paise) : KIND_LABEL[a.kind] || a.kind, a.severity === "danger" ? "danger" : "warn"));
        item.appendChild(top);
        item.appendChild(ctx.el("span", "stream-title", a.title));
        if (a.payee_vpa) {
          item.appendChild(ctx.el("span", "stream-sub", a.payee_vpa + (a.simulated ? " · SIMULATED" : "")));
        }
        alertP.body.appendChild(item);
      });

      // mandates
      ctx.clearNode(mandP.body);
      if (!o.mandates.length) {
        mandP.body.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("No mandates created in Ask yet. Shop Safe runs use a fresh demo lock each time.", "ಇನ್ನೂ ಅನುಮತಿ ಇಲ್ಲ.")));
      }
      o.mandates.slice(0, 4).forEach(function (m) {
        var row = ctx.el("div", "entity-row" + (m.active ? "" : " inactive"));
        var pct = m.budget_paise ? Math.min(100, Math.round((m.spent_paise * 100) / m.budget_paise)) : 0;
        var left = stack(ctx, m.item, ctx.formatInr(m.spent_paise) + " / " + ctx.formatInr(m.budget_paise) + " · " + (m.active ? ctx.labelText("active", "ಸಕ್ರಿಯ") : m.revoked ? "revoked" : "expired"));
        var bar = ctx.el("span", "ov-bar");
        var fill = ctx.el("span", "ov-bar-fill");
        fill.style.width = pct + "%";
        bar.appendChild(fill);
        left.appendChild(bar);
        row.appendChild(left);
        row.appendChild(statusPill(ctx, pct + "%", pct >= 90 ? "danger" : pct >= 60 ? "warn" : "ok"));
        mandP.body.appendChild(row);
      });

      // repeatedly blocked payees (from the real feed)
      var byPayee = {};
      feed.forEach(function (e) {
        if (e.verdict !== "BLOCKED") {
          return;
        }
        var p = byPayee[e.payee_vpa] || (byPayee[e.payee_vpa] = { n: 0, shops: {}, cities: {} });
        p.n++;
        p.shops[e.merchant_id] = 1;
        if (e.city) {
          p.cities[e.city] = 1;
        }
      });
      var payees = Object.keys(byPayee).sort(function (a, b) {
        return byPayee[b].n - byPayee[a].n;
      }).slice(0, 5);
      ctx.clearNode(payeeP.body);
      if (!payees.length) {
        payeeP.body.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("No blocked payees yet.", "ಇನ್ನೂ ಇಲ್ಲ.")));
      }
      payees.forEach(function (vpa) {
        var p = byPayee[vpa];
        var row = ctx.el("div", "entity-row");
        row.appendChild(stack(ctx, vpa, plural(Object.keys(p.shops).length, "shop", "shops") + " · " + plural(Object.keys(p.cities).length, "simulated city", "simulated cities"), "mono"));
        row.appendChild(statusPill(ctx, plural(p.n, "block", "blocks"), "danger"));
        payeeP.body.appendChild(row);
      });

      // cities
      ctx.clearNode(cityP.body);
      var cities = cmap.cities.filter(function (c) {
        return c.authorized + c.blocked + c.pending > 0;
      }).sort(function (a, b) {
        return b.authorized + b.blocked + b.pending - (a.authorized + a.blocked + a.pending);
      });
      if (!cities.length) {
        cityP.body.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("No simulated cities yet. Scam Lab → Simulate traffic adds them.", "ಇನ್ನೂ ಇಲ್ಲ.")));
      }
      cities.slice(0, 6).forEach(function (c) {
        var row = ctx.el("div", "entity-row");
        row.appendChild(stack(ctx, "⌖ " + c.city, plural(c.authorized + c.blocked + c.pending, "decision", "decisions")));
        var r = ctx.el("div", "cell-row");
        r.appendChild(statusPill(ctx, c.authorized + " ✓", "ok"));
        r.appendChild(statusPill(ctx, c.blocked + " ✗", c.blocked ? "danger" : "muted"));
        row.appendChild(r);
        cityP.body.appendChild(row);
      });
      if (cmap.untagged) {
        cityP.body.appendChild(ctx.el("p", "ref-sub", cmap.untagged + ctx.labelText(" decisions have no simulated city.", " ನಿರ್ಧಾರಗಳಿಗೆ ಊರು ಇಲ್ಲ.")));
      }

      // integrations
      ctx.clearNode(integP.body);
      [
        ["Telegram family approval", o.integrations.telegram, "#family"],
        ["Razorpay test mode", o.integrations.razorpay, "#settings/status"],
        ["Agent Door (MCP)", o.integrations.agent_door, "#agentdoor"],
        ["Mandate Passport (ML-DSA-65)", o.integrations.passport, "#passport"]
      ].forEach(function (x) {
        var row = ctx.el("a", "entity-row");
        row.href = x[2];
        row.appendChild(stack(ctx, x[0], null));
        row.appendChild(statusPill(ctx, x[1] ? ctx.labelText("Connected", "ಸಂಪರ್ಕಿತ") : ctx.labelText("Not configured", "ಹೊಂದಿಸಿಲ್ಲ"), x[1] ? "ok" : "muted"));
        integP.body.appendChild(row);
      });
    }

    load();
    var timer = setInterval(function () {
      if (!document.body.contains(panelNode) || panelNode.classList.contains("hidden")) {
        clearInterval(timer);
        if (!document.body.contains(panelNode) && overviewMap) {
          overviewMap.destroy();
          overviewMap = null;
        }
        return;
      }
      load();
    }, 5000);
  }

  // ---------- Large payments sub-tab (reference: fraud/large-transactions) ----------

  var largeTimer = null;

  function renderLarge(panelNode, ctx) {
    if (largeTimer) {
      clearInterval(largeTimer);
      largeTimer = null;
    }
    var st = { data: null, q: "", verdict: "ALL", origin: "ALL" };
    panelNode.appendChild(pageHead(
      ctx,
      ctx.labelText("HIGH-VALUE MONITOR · READ-ONLY", "ಹೆಚ್ಚಿನ ಮೌಲ್ಯ ಮೇಲ್ವಿಚಾರಣೆ"),
      ctx.labelText("Large payments", "ದೊಡ್ಡ ಪಾವತಿಗಳು"),
      ctx.labelText("Decisions at or above the threshold, and every family approval. Approving stays with the family (Telegram) or the user.", "ಮಿತಿಗಿಂತ ಹೆಚ್ಚಿನ ಪಾವತಿಗಳು ಮತ್ತು ಕುಟುಂಬ ಅನುಮೋದನೆಗಳು. ಇಲ್ಲಿ ಅನುಮೋದಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ."),
      null
    ));
    var kpis = ctx.el("div", "");
    panelNode.appendChild(kpis);

    var bar = ctx.el("form", "ref-filterbar");
    bar.appendChild(searchBox(ctx, ctx.labelText("Search #, shop, payee, city…", "ಹುಡುಕಿ…"), "", function (v) {
      st.q = v;
      drawTable();
    }));
    var sels = ctx.el("div", "ref-filter-selects");
    sels.appendChild(selectBox(ctx, "Verdict", [["ALL", "All status"], ["AUTHORIZED", "Authorized"], ["BLOCKED", "Blocked"], ["PENDING_APPROVAL", "Pending approval"]], "ALL", function (v) {
      st.verdict = v;
      drawTable();
    }));
    sels.appendChild(selectBox(ctx, "Origin", [["ALL", "Real + simulated"], ["REAL", "Real only"], ["SIM", "Simulated only"]], "ALL", function (v) {
      st.origin = v;
      drawTable();
    }));
    var minWrap = ctx.el("label", "ref-min");
    minWrap.appendChild(ctx.el("span", "", "≥ Rs"));
    var input = ctx.el("input", "ref-input");
    input.type = "number";
    input.min = "1";
    input.step = "1";
    input.value = String(window.DWARAPALA_LARGE_RS || 2500);
    input.setAttribute("aria-label", "Minimum amount in rupees");
    minWrap.appendChild(input);
    sels.appendChild(minWrap);
    var apply = ctx.el("button", "ref-btn ref-btn-primary", ctx.labelText("Apply", "ಅನ್ವಯಿಸಿ"));
    apply.type = "submit";
    sels.appendChild(apply);
    bar.appendChild(sels);
    panelNode.appendChild(bar);

    var approvalsP = panel(ctx, ctx.labelText("Family approvals", "ಕುಟುಂಬ ಅನುಮೋದನೆಗಳು"), null, null);
    panelNode.appendChild(approvalsP.node);
    var tableP = panel(ctx, ctx.labelText("High-value decisions", "ಹೆಚ್ಚಿನ ಮೌಲ್ಯದ ನಿರ್ಧಾರಗಳು"), null, null);
    panelNode.appendChild(tableP.node);
    var counters = [];

    function drawKpis() {
      var d = st.data.decisions;
      var total = d.reduce(function (s, e) {
        return s + e.amount_paise;
      }, 0);
      var blocked = d.filter(function (e) {
        return e.verdict === "BLOCKED";
      });
      var blockedSum = blocked.reduce(function (s, e) {
        return s + e.amount_paise;
      }, 0);
      var largest = d.reduce(function (m, e) {
        return !m || e.amount_paise > m.amount_paise ? e : m;
      }, null);
      ctx.clearNode(kpis);
      kpis.appendChild(kpiStrip(ctx, [
        { label: ctx.labelText("Total value", "ಒಟ್ಟು ಮೌಲ್ಯ"), value: ctx.formatInr(total), sub: ctx.labelText("At or above ", "ಮಿತಿ ") + ctx.formatInr(st.data.min_paise), tone: "gold" },
        { label: ctx.labelText("Large decisions", "ದೊಡ್ಡ ನಿರ್ಧಾರಗಳು"), value: d.length, sub: ctx.labelText("Newest 100 shown", "ಇತ್ತೀಚಿನ 100") },
        { label: ctx.labelText("Blocked", "ತಡೆ"), value: blocked.length, sub: ctx.formatInr(blockedSum) + ctx.labelText(" stopped", " ತಡೆಯಲಾಗಿದೆ"), tone: "danger" },
        { label: ctx.labelText("Largest", "ಅತಿ ದೊಡ್ಡ"), value: largest ? ctx.formatInr(largest.amount_paise) : "—", sub: largest ? largest.merchant_id + " · #" + largest.index : ctx.labelText("None yet", "ಇನ್ನೂ ಇಲ್ಲ") },
        { label: ctx.labelText("Average", "ಸರಾಸರಿ"), value: d.length ? ctx.formatInr(Math.round(total / d.length)) : "—", sub: ctx.labelText("Per large decision", "ಪ್ರತಿ ನಿರ್ಧಾರ") }
      ], "kpi-5"));
    }

    function drawApprovals() {
      counters = [];
      ctx.clearNode(approvalsP.body);
      var aps = st.data.approvals;
      approvalsP.head.querySelector("h4").textContent = ctx.labelText("Family approvals", "ಕುಟುಂಬ ಅನುಮೋದನೆಗಳು") + " (" + aps.length + ")";
      if (!aps.length) {
        approvalsP.body.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("None yet. Turn on “Family approval above Rs 2,500” in Shop Safe and buy BeatMart (Rs 2,799).", "ಇನ್ನೂ ಇಲ್ಲ.")));
        return;
      }
      approvalsP.body.appendChild(dataTable(ctx, [
        { label: "Decision", cell: function (a) {
          return stack(ctx, "#" + a.index, timeOnly(a.time), "mono");
        } },
        { label: "Shop / Payee", cell: function (a) {
          return stack(ctx, a.merchant_id, a.payee_vpa);
        } },
        { label: "Amount", cell: function (a) {
          return ctx.el("span", "cell-amount", ctx.formatInr(a.amount_paise));
        } },
        { label: "State", cell: function (a) {
          var d = ctx.el("div", "cell-stack");
          d.appendChild(statusPill(ctx, a.state.toUpperCase(), a.state === "approved" ? "ok" : a.state === "pending" ? "warn" : "danger"));
          if (a.state === "pending") {
            var cd = ctx.el("span", "cell-sub", "");
            counters.push({ node: cd, left: a.seconds_left });
            d.appendChild(cd);
          }
          return d;
        } }
      ], aps, "", function (a) {
        openDetail(a.index);
      }));
      tick();
    }

    function tick() {
      counters.forEach(function (c) {
        var m = Math.floor(c.left / 60);
        var s = c.left % 60;
        c.node.textContent = c.left > 0
          ? ctx.labelText("Expires in ", "ಅವಧಿ ಮುಗಿಯಲು ") + m + ":" + (s < 10 ? "0" : "") + s
          : ctx.labelText("Expired (blocked, spend released)", "ಅವಧಿ ಮುಗಿದಿದೆ");
      });
    }

    function drawTable() {
      if (!st.data) {
        return;
      }
      var q = st.q.trim().toLowerCase();
      var rows = st.data.decisions.filter(function (e) {
        if (st.verdict !== "ALL" && e.verdict !== st.verdict) {
          return false;
        }
        if (st.origin === "SIM" && !e.simulated) {
          return false;
        }
        if (st.origin === "REAL" && e.simulated) {
          return false;
        }
        return !q || ["#" + e.index, e.merchant_id, e.payee_vpa, e.city || ""].join(" ").toLowerCase().indexOf(q) !== -1;
      });
      ctx.clearNode(tableP.body);
      tableP.body.appendChild(dataTable(ctx, [
        { label: "Decision", cell: function (e) {
          return stack(ctx, "#" + e.index, timeOnly(e.time), "mono");
        } },
        { label: "Shop", cell: function (e) {
          return stack(ctx, e.merchant_id, e.agent || e.source || null);
        } },
        { label: "Payee", cell: function (e) {
          return ctx.el("span", "mono small", e.payee_vpa);
        } },
        { label: "Amount", cell: function (e) {
          return ctx.el("span", "cell-amount", ctx.formatInr(e.amount_paise));
        } },
        { label: "Failed checks", cell: function (e) {
          return (e.failed || []).length ? ctx.el("span", "cell-reason", e.failed.map(function (f) {
            return f.check;
          }).join(", ")) : ctx.el("span", "muted", "none");
        } },
        { label: "Location", cell: function (e) {
          return locationCell(ctx, e);
        } },
        { label: "Status", cell: function (e) {
          var d = ctx.el("div", "cell-row");
          d.appendChild(statusPill(ctx, verdictLabel(e.verdict), verdictTone(e.verdict)));
          if (e.simulated) {
            d.appendChild(ctx.el("span", "tag-sim", "SIM"));
          }
          return d;
        } }
      ], rows, st.data.decisions.length ? ctx.labelText("No large payments match these filters.", "ಹೊಂದುವವು ಇಲ್ಲ.") : ctx.labelText("No decisions at or above this amount yet.", "ಇನ್ನೂ ಇಲ್ಲ."), function (e) {
        openDetail(e.index);
      }));
    }

    async function load() {
      var rs = Math.max(1, Math.round(Number(input.value) || 2500));
      window.DWARAPALA_LARGE_RS = rs;
      try {
        st.data = await ctx.apiCall("GET", "/demo/large?min_paise=" + rs * 100, undefined, false);
        drawKpis();
        drawApprovals();
        drawTable();
      } catch (err) {
        ctx.clearNode(kpis);
        kpis.appendChild(ctx.el("p", "muted", err.message));
      }
    }

    bar.addEventListener("submit", function (e) {
      e.preventDefault();
      load();
    });
    load();
    largeTimer = setInterval(function () {
      if (!document.body.contains(panelNode)) {
        clearInterval(largeTimer);
        largeTimer = null;
        return;
      }
      counters.forEach(function (c) {
        c.left = Math.max(0, c.left - 1);
      });
      tick();
    }, 1000);
  }

  // ---------- register ----------

  window.DWARAPALA_SECTIONS = window.DWARAPALA_SECTIONS || {};
  window.DWARAPALA_SECTIONS.watch = [
    { id: "overview", en: "Overview", kn: "ಅವಲೋಕನ", render: renderOverview },
    { id: "large", en: "Large payments", kn: "ದೊಡ್ಡ ಪಾವತಿಗಳು", render: renderLarge },
    { id: "map", en: "Map", kn: "ನಕ್ಷೆ", render: renderMap }
  ];

  // Shared reference-layout components for the other v1.1 sections (scamlab.js, qr.js, ...).
  window.DWARAPALA_UI = {
    pageHead: pageHead,
    linkBtn: linkBtn,
    livePill: livePill,
    kpiStrip: kpiStrip,
    panel: panel,
    selectBox: selectBox,
    searchBox: searchBox,
    dataTable: dataTable,
    stack: stack,
    statusPill: statusPill,
    verdictTone: verdictTone,
    verdictLabel: verdictLabel,
    timeOnly: timeOnly,
    plural: plural,
    barList: barList,
    openDetail: openDetail
  };

  window.DWARAPALA_WATCH = { closeDrawer: closeDrawer,
    openDetail: openDetail,
    renderLedger: renderLedger,
    refreshOverview: function () {}
  };

  document.addEventListener("DOMContentLoaded", function () {
    // app.js finishes its own init first (same event, registered earlier).
    setTimeout(function () {
      if (!window.DWARAPALA_APP) {
        return;
      }
      setFilter("all");
      refreshAlerts();
      setInterval(refreshAlerts, 4000);
    }, 0);
  });
})();
