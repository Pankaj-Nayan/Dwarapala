/* Dwarapala v1.1 — Check Before Pay → QR intelligence (reference: admin/qr).
 * Real data only: GET /demo/qr/history (PIN). No scan locations exist, so the reference's
 * dispersal map becomes a "By payee" ledger. All parsed QR strings render as inert text.
 */
(function () {
  "use strict";

  var LEVEL_TONE = { red: "danger", amber: "warn", green: "ok" };
  var LEVEL_RANK = { green: 0, amber: 1, red: 2 };

  function render(panelNode, ctx) {
    var ui = window.DWARAPALA_UI;
    var st = { data: null, view: "checks", q: "", level: "ALL", selected: null };
    panelNode.appendChild(ui.pageHead(
      ctx,
      ctx.labelText("QR INTELLIGENCE · ADVISORY", "QR ಮಾಹಿತಿ · ಸಲಹೆ"),
      ctx.labelText("QR payload directory", "QR ಪೇಲೋಡ್ ಡೈರೆಕ್ಟರಿ"),
      ctx.labelText("Every QR checked in Check Before Pay, decoded into its fields, with the scam types found. Advisory only: the gateway never reads this.", "ಪರಿಶೀಲಿಸಿದ ಪ್ರತಿ QR. ಸಲಹೆ ಮಾತ್ರ."),
      [ui.linkBtn(ctx, ctx.labelText("Check a QR", "QR ಪರಿಶೀಲಿಸಿ"), "#check", true)]
    ));
    var kpis = ctx.el("div", "");
    panelNode.appendChild(kpis);

    var bar = ctx.el("div", "ref-filterbar");
    var tabs = ctx.el("div", "ref-tabs");
    var tabBtns = {};
    [["checks", ctx.labelText("Checks", "ಪರಿಶೀಲನೆಗಳು")], ["payees", ctx.labelText("By payee", "ಪಾವತಿದಾರರ ಪ್ರಕಾರ")]].forEach(function (t) {
      var b = ctx.el("button", "ref-tab" + (st.view === t[0] ? " active" : ""), t[1]);
      b.type = "button";
      b.addEventListener("click", function () {
        st.view = t[0];
        Object.keys(tabBtns).forEach(function (k) {
          tabBtns[k].classList.toggle("active", k === st.view);
        });
        draw();
      });
      tabBtns[t[0]] = b;
      tabs.appendChild(b);
    });
    bar.appendChild(tabs);
    bar.appendChild(ui.searchBox(ctx, ctx.labelText("Search payee, name, scam type…", "ಹುಡುಕಿ…"), "", function (v) {
      st.q = v;
      draw();
    }));
    var sels = ctx.el("div", "ref-filter-selects");
    sels.appendChild(ui.selectBox(ctx, "Risk level", [["ALL", "All levels"], ["red", "Red"], ["amber", "Amber"], ["green", "Green"]], "ALL", function (v) {
      st.level = v;
      draw();
    }));
    bar.appendChild(sels);
    panelNode.appendChild(bar);

    var layout = ctx.el("div", "qr-layout");
    var main = ctx.el("div", "ref-panel");
    var side = ctx.el("div", "qr-side");
    var inspector = ctx.el("div", "ref-panel");
    var typesP = ui.panel(ctx, ctx.labelText("Most common scam types", "ಸಾಮಾನ್ಯ ವಂಚನೆ ಪ್ರಕಾರಗಳು"), null, null);
    side.appendChild(inspector);
    side.appendChild(typesP.node);
    layout.appendChild(main);
    layout.appendChild(side);
    panelNode.appendChild(layout);

    function fieldsOf(e) {
      return (e.fields && e.fields.fields) || [];
    }
    function fieldValue(e, key) {
      var f = fieldsOf(e).filter(function (x) {
        return x.key === key;
      })[0];
      return f ? f.value : null;
    }

    function matches(e) {
      if (st.level !== "ALL" && e.level !== st.level) {
        return false;
      }
      var q = st.q.trim().toLowerCase();
      if (!q) {
        return true;
      }
      return [e.payee || "", fieldValue(e, "pn") || "", (e.scam_types || []).join(" ")].join(" ").toLowerCase().indexOf(q) !== -1;
    }

    function levelPill(e) {
      return ui.statusPill(ctx, String(e.level).toUpperCase() + " · " + e.score, LEVEL_TONE[e.level] || "muted");
    }

    function drawInspector() {
      ctx.clearNode(inspector);
      inspector.appendChild(ctx.el("span", "ref-eyebrow", ctx.labelText("DECODED PAYLOAD", "ಡಿಕೋಡ್ ಮಾಡಿದ ಪೇಲೋಡ್")));
      var e = st.selected;
      if (!e) {
        inspector.appendChild(ctx.el("p", "ref-empty-inline", ctx.labelText("Select a row to see every decoded field.", "ಸಾಲನ್ನು ಆರಿಸಿ.")));
        return;
      }
      var top = ctx.el("div", "cell-row");
      top.appendChild(ctx.el("span", "insp-id mono", e.payee || ctx.labelText("No payee", "ಪಾವತಿದಾರ ಇಲ್ಲ")));
      top.appendChild(levelPill(e));
      inspector.appendChild(top);
      if (e.amount_paise !== null && e.amount_paise !== undefined) {
        inspector.appendChild(ctx.el("div", "insp-amount", ctx.formatInr(e.amount_paise)));
      }
      var kv = ctx.el("dl", "kv-list");
      kv.appendChild(ctx.el("dt", "", ctx.labelText("Checked at", "ಸಮಯ")));
      kv.appendChild(ctx.el("dd", "", ctx.formatDateTime(e.at)));
      fieldsOf(e).forEach(function (f) {
        kv.appendChild(ctx.el("dt", "", f.label + " (" + f.key + ")"));
        kv.appendChild(ctx.el("dd", "mono small", f.value));
      });
      inspector.appendChild(kv);
      var types = ctx.el("div", "cell-row");
      (e.scam_types || []).forEach(function (t) {
        types.appendChild(ui.statusPill(ctx, t, "danger"));
      });
      if (!(e.scam_types || []).length) {
        types.appendChild(ui.statusPill(ctx, ctx.labelText("No scam type found", "ವಂಚನೆ ಕಂಡುಬಂದಿಲ್ಲ"), "ok"));
      }
      inspector.appendChild(types);
    }

    function draw() {
      if (!st.data) {
        return;
      }
      ctx.clearNode(main);
      var rows = st.data.entries.filter(matches);
      if (st.view === "checks") {
        var head = ctx.el("div", "ref-panel-head");
        head.appendChild(ctx.el("h4", "", ctx.labelText("QR checks", "QR ಪರಿಶೀಲನೆಗಳು")));
        head.appendChild(ctx.el("span", "ref-count", rows.length + " / " + st.data.entries.length));
        main.appendChild(head);
        main.appendChild(ui.dataTable(ctx, [
          { label: "Checked", cell: function (e) {
            return ui.stack(ctx, ui.timeOnly(e.at), "#" + e.id, "mono");
          } },
          { label: "Payee (pa)", cell: function (e) {
            return ui.stack(ctx, e.payee || "—", fieldValue(e, "pn") || null, "mono");
          } },
          { label: "Amount", cell: function (e) {
            return ctx.el("span", "cell-amount", e.amount_paise !== null && e.amount_paise !== undefined ? ctx.formatInr(e.amount_paise) : "—");
          } },
          { label: "Risk", cell: function (e) {
            return levelPill(e);
          } },
          { label: "Scam types", cell: function (e) {
            return (e.scam_types || []).length ? ctx.el("span", "cell-reason", e.scam_types.join("; ")) : ctx.el("span", "muted", "none");
          } }
        ], rows, st.data.entries.length ? ctx.labelText("No QR checks match.", "ಹೊಂದುವವು ಇಲ್ಲ.") : ctx.labelText("No QR checked yet. Check a QR payload to begin its history.", "ಇನ್ನೂ ಇಲ್ಲ."), function (e) {
          st.selected = e;
          drawInspector();
        }));
      } else {
        var by = {};
        rows.forEach(function (e) {
          var k = e.payee || "(no payee)";
          var g = by[k] || (by[k] = { payee: k, n: 0, worst: "green", types: {}, names: {}, last: e });
          g.n++;
          if (LEVEL_RANK[e.level] > LEVEL_RANK[g.worst]) {
            g.worst = e.level;
          }
          (e.scam_types || []).forEach(function (t) {
            g.types[t] = 1;
          });
          var pn = fieldValue(e, "pn");
          if (pn) {
            g.names[pn] = 1;
          }
        });
        var groups = Object.keys(by).map(function (k) {
          return by[k];
        }).sort(function (a, b) {
          return LEVEL_RANK[b.worst] - LEVEL_RANK[a.worst] || b.n - a.n;
        });
        var head2 = ctx.el("div", "ref-panel-head");
        head2.appendChild(ctx.el("h4", "", ctx.labelText("Payee ledger", "ಪಾವತಿದಾರರ ದಾಖಲೆ")));
        head2.appendChild(ctx.el("span", "ref-count", ui.plural(groups.length, "payee", "payees")));
        main.appendChild(head2);
        main.appendChild(ui.dataTable(ctx, [
          { label: "Payee (pa)", cell: function (g) {
            return ui.stack(ctx, g.payee, Object.keys(g.names).join(", ") || null, "mono");
          } },
          { label: "Checks", cell: function (g) {
            return ctx.el("span", "cell-amount", String(g.n));
          } },
          { label: "Worst level", cell: function (g) {
            return ui.statusPill(ctx, String(g.worst).toUpperCase(), LEVEL_TONE[g.worst]);
          } },
          { label: "Names shown", cell: function (g) {
            var n = Object.keys(g.names).length;
            return ui.statusPill(ctx, ui.plural(n, "name", "names"), n > 1 ? "warn" : "muted");
          } },
          { label: "Scam types", cell: function (g) {
            var t = Object.keys(g.types);
            return t.length ? ctx.el("span", "cell-reason", t.join("; ")) : ctx.el("span", "muted", "none");
          } }
        ], groups, ctx.labelText("No payees yet.", "ಇನ್ನೂ ಇಲ್ಲ."), function (g) {
          st.selected = g.last;
          drawInspector();
        }));
      }
    }

    async function load() {
      try {
        st.data = await ctx.apiCall("GET", "/demo/qr/history?limit=500", undefined, true);
      } catch (err) {
        ctx.clearNode(kpis);
        if (err.message !== "PIN_REQUIRED" && err.message !== "UNAUTHORIZED") {
          kpis.appendChild(ctx.el("p", "muted", err.message));
        }
        return;
      }
      var e = st.data.entries;
      var count = function (lvl) {
        return e.filter(function (x) {
          return x.level === lvl;
        }).length;
      };
      var payees = {};
      e.forEach(function (x) {
        if (x.payee) {
          payees[x.payee] = 1;
        }
      });
      ctx.clearNode(kpis);
      kpis.appendChild(ui.kpiStrip(ctx, [
        { label: ctx.labelText("QR checks kept", "ಉಳಿಸಿದ QR"), value: st.data.count, sub: ctx.labelText("Latest 500 retained", "ಇತ್ತೀಚಿನ 500"), tone: "gold" },
        { label: ctx.labelText("Red", "ಕೆಂಪು"), value: count("red"), sub: ctx.labelText("Do not pay", "ಪಾವತಿಸಬೇಡಿ"), tone: "danger" },
        { label: ctx.labelText("Amber", "ಹಳದಿ"), value: count("amber"), sub: ctx.labelText("Check carefully", "ಎಚ್ಚರಿಕೆ"), tone: "warn" },
        { label: ctx.labelText("Green", "ಹಸಿರು"), value: count("green"), sub: ctx.labelText("No warning found", "ಎಚ್ಚರಿಕೆ ಇಲ್ಲ"), tone: "ok" },
        { label: ctx.labelText("Distinct payees", "ಪಾವತಿದಾರರು"), value: Object.keys(payees).length, sub: ctx.labelText("UPI IDs seen in QRs", "QR ನಲ್ಲಿನ UPI ID") }
      ], "kpi-5"));
      ctx.clearNode(typesP.body);
      typesP.body.appendChild(ui.barList(ctx, Object.keys(st.data.scam_types).sort(function (a, b) {
        return st.data.scam_types[b] - st.data.scam_types[a];
      }).map(function (k) {
        return { label: k, value: st.data.scam_types[k], tone: "danger" };
      }), ctx.labelText("No scam types found yet.", "ಇನ್ನೂ ಇಲ್ಲ.")));
      draw();
      drawInspector();
    }
    load();
  }

  window.DWARAPALA_SECTIONS = window.DWARAPALA_SECTIONS || {};
  window.DWARAPALA_SECTIONS.check = [{ id: "history", en: "QR intelligence", kn: "QR ಮಾಹಿತಿ", render: render }];
})();
