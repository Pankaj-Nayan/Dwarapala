/* Dwarapala v1.1 — Black Box: Cases (#blackbox/cases), Learning (#blackbox/learning) & Watch Drawer Hook.
 * Uses /admin/reports, /admin/cases*, /admin/labels, /admin/learning.
 * All API text is rendered with textContent (ctx.el), never innerHTML.
 */
(function () {
  "use strict";

  function H() {
    return window.DWARAPALA_SECTION_HELPERS;
  }

  function makeSelect(ctx, label, options) {
    var wrap = ctx.el("div", "control-group");
    wrap.appendChild(ctx.el("label", "control-label", label));
    var sel = ctx.el("select", "select-input");
    options.forEach(function (opt) {
      var o = ctx.el("option", "", opt.label);
      o.value = opt.value;
      sel.appendChild(o);
    });
    wrap.appendChild(sel);
    return { node: wrap, select: sel };
  }

  function formatPct(metric) {
    if (!metric || metric.value === null || metric.value === undefined) {
      return "— (0 labelled)";
    }
    return (Number(metric.value) * 100).toFixed(1) + "% (n=" + metric.label_count + ")";
  }

  function adminLockedView(panel, ctx, target, title) {
    panel.appendChild(H().adminOnlyNote(ctx));
    var link = ctx.el("a", "pill pill-gold", ctx.labelText("Unlock Admin in Settings", "ಸೆಟ್ಟಿಂಗ್ಸ್‌ನಲ್ಲಿ ಅಡ್ಮಿನ್ ತೆರೆಯಿರಿ"));
    link.href = "#settings/admin";
    panel.appendChild(link);
    H().renderAuditList(ctx, panel, target, title);
  }

  // ---------- Black Box → Cases ----------

  async function renderCases(panel, ctx) {
    panel.appendChild(
      H().note(
        ctx,
        ctx.labelText(
          "Group flagged decisions, alerts, Check Before Pay observations and Shield flags into investigation cases.",
          "ಗುರುತಿಸಿದ ನಿರ್ಧಾರಗಳು, ಎಚ್ಚರಿಕೆಗಳು ಮತ್ತು ಪರಿಶೀಲನೆಗಳನ್ನು ಪ್ರಕರಣಗಳಾಗಿ ಸಂಗ್ರಹಿಸಿ."
        )
      )
    );

    if (!ctx.isAdmin()) {
      adminLockedView(panel, ctx, "cases", ctx.labelText("Case admin audit", "ಪ್ರಕರಣ ಅಡ್ಮಿನ್ ಆಡಿಟ್"));
      return;
    }

    var statusMsg = ctx.el("p", "muted", ctx.labelText("Loading cases and reports…", "ಪ್ರಕರಣಗಳನ್ನು ಲೋಡ್ ಮಾಡಲಾಗುತ್ತಿದೆ…"));
    panel.appendChild(statusMsg);

    var reports = [];
    var casesList = [];
    try {
      var res = await Promise.all([ctx.adminCall("GET", "/admin/reports"), ctx.adminCall("GET", "/admin/cases")]);
      reports = (res[0] && res[0].reports) || [];
      casesList = (res[1] && res[1].cases) || [];
      statusMsg.remove();
    } catch (err) {
      statusMsg.remove();
      H().errorBox(ctx, panel, err);
      return;
    }

    var flaggable = reports.filter(function (r) {
      return r.predicted !== "negative";
    });

    // Create case card
    var createCard = ctx.el("div", "control-panel");
    createCard.appendChild(ctx.el("h3", "", ctx.labelText("Open a new case", "ಹೊಸ ಪ್ರಕರಣ ತೆರೆಯಿರಿ")));
    if (!flaggable.length) {
      createCard.appendChild(
        H().note(
          ctx,
          ctx.labelText(
            "No flagged observations yet. Trigger a blocked attack in Shop Safe / Scam Lab, an amber/red check in Check Before Pay, or a Shield flag first.",
            "ಇನ್ನೂ ಯಾವುದೇ ಎಚ್ಚರಿಕೆ ಅಥವಾ ತಡೆದ ಪಾವತಿ ಇಲ್ಲ."
          )
        )
      );
    } else {
      var form = ctx.el("form", "");
      var repSel = makeSelect(
        ctx,
        ctx.labelText("Flagged observation / alert", "ಗುರುತಿಸಿದ ದಾಖಲೆ"),
        flaggable.map(function (r) {
          return {
            value: r.key,
            label: "[" + r.kind + "] " + r.summary + " (" + r.key.slice(0, 28) + ")"
          };
        })
      );
      form.appendChild(repSel.node);

      var titleWrap = ctx.el("div", "control-group");
      titleWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("Case title", "ಪ್ರಕರಣದ ಶೀರ್ಷಿಕೆ")));
      var titleIn = ctx.el("input", "text-input");
      titleIn.type = "text";
      titleIn.maxLength = 160;
      titleIn.placeholder = ctx.labelText("e.g. Refund desk payee impersonation", "ಉದಾ: ನಕಲಿ ರಿಫಂಡ್ ವಂಚನೆ");
      titleWrap.appendChild(titleIn);
      form.appendChild(titleWrap);

      var reason = H().reasonField(ctx);
      form.appendChild(reason.node);

      var btn = ctx.el("button", "pill pill-gold", ctx.labelText("Create case", "ಪ್ರಕರಣ ರಚಿಸಿ"));
      btn.type = "submit";
      form.appendChild(btn);

      var createOut = ctx.el("div", "result-slot");
      form.appendChild(createOut);

      form.addEventListener("submit", async function (e) {
        e.preventDefault();
        ctx.clearNode(createOut);
        btn.disabled = true;
        try {
          var created = await ctx.adminCall("POST", "/admin/cases", {
            title: titleIn.value.trim(),
            report_key: repSel.select.value,
            reason: reason.input.value.trim()
          });
          selectedCaseId = created.id;
          ctx.refresh("blackbox");
        } catch (err) {
          H().errorBox(ctx, createOut, err);
        } finally {
          btn.disabled = false;
        }
      });
      createCard.appendChild(form);
    }
    panel.appendChild(createCard);

    // Cases list + filter
    var listCard = ctx.el("div", "control-panel");
    listCard.appendChild(ctx.el("h3", "", ctx.labelText("Cases", "ಪ್ರಕರಣಗಳು") + " (" + casesList.length + ")"));
    var activeFilter = "all";
    var filterRow = ctx.el("div", "chip-row");
    var listHost = ctx.el("div", "feed-list");
    var detailHost = ctx.el("div", "");

    function drawList() {
      ctx.clearNode(listHost);
      var shown = activeFilter === "all" ? casesList : casesList.filter(function (c) { return c.status === activeFilter; });
      if (!shown.length) {
        listHost.appendChild(ctx.el("p", "muted", ctx.labelText("No matching cases.", "ಯಾವುದೇ ಪ್ರಕರಣವಿಲ್ಲ.")));
        return;
      }
      shown.forEach(function (c) {
        var row = ctx.el("button", "feed-item clickable");
        row.type = "button";
        var top = ctx.el("div", "feed-top");
        top.appendChild(ctx.el("span", "", c.id + " · " + c.title));
        top.appendChild(ctx.el("span", "pill", c.status.toUpperCase()));
        row.appendChild(top);
        row.appendChild(
          ctx.el("div", "feed-sub", c.reports + " report(s) · Updated " + ctx.formatDateTime(c.updated_at))
        );
        row.addEventListener("click", function () {
          loadCaseDetail(c.id);
        });
        listHost.appendChild(row);
      });
    }

    ["all", "open", "investigating", "resolved", "dismissed"].forEach(function (st) {
      var b = ctx.el("button", "subtab-btn" + (st === activeFilter ? " active" : ""), st.toUpperCase());
      b.type = "button";
      b.addEventListener("click", function () {
        activeFilter = st;
        filterRow.querySelectorAll(".subtab-btn").forEach(function (x) {
          x.classList.toggle("active", x === b);
        });
        drawList();
      });
      filterRow.appendChild(b);
    });

    listCard.appendChild(filterRow);
    listCard.appendChild(listHost);
    panel.appendChild(listCard);
    panel.appendChild(detailHost);
    drawList();

    async function loadCaseDetail(caseId) {
      ctx.clearNode(detailHost);
      detailHost.appendChild(ctx.el("p", "muted", ctx.labelText("Loading case details…", "ವಿವರಗಳನ್ನು ಲೋಡ್ ಮಾಡಲಾಗುತ್ತಿದೆ…")));
      try {
        var d = await ctx.adminCall("GET", "/admin/cases/" + encodeURIComponent(caseId));
        ctx.clearNode(detailHost);
        var box = ctx.el("div", "control-panel");
        var head = ctx.el("div", "row-between");
        head.appendChild(ctx.el("h3", "", d.id + " · " + d.title));
        head.appendChild(ctx.el("span", "pill pill-gold", d.status.toUpperCase()));
        box.appendChild(head);
        box.appendChild(
          ctx.el("p", "muted", "Created " + ctx.formatDateTime(d.created_at) + " · Updated " + ctx.formatDateTime(d.updated_at))
        );

        // Status transition
        var stForm = ctx.el("form", "split-box");
        stForm.appendChild(ctx.el("h3", "", ctx.labelText("Change case status", "ಸ್ಥಿತಿ ಬದಲಾಯಿಸಿ")));
        var stSel = makeSelect(ctx, ctx.labelText("New status", "ಹೊಸ ಸ್ಥಿತಿ"), [
          { value: "open", label: "open" },
          { value: "investigating", label: "investigating" },
          { value: "resolved", label: "resolved" },
          { value: "dismissed", label: "dismissed" }
        ]);
        stSel.select.value = d.status;
        var stReason = H().reasonField(ctx);
        var stBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Update status", "ಸ್ಥಿತಿ ನವೀಕರಿಸಿ"));
        stBtn.type = "submit";
        var stOut = ctx.el("div", "result-slot");
        stForm.appendChild(stSel.node);
        stForm.appendChild(stReason.node);
        stForm.appendChild(stBtn);
        stForm.appendChild(stOut);
        stForm.addEventListener("submit", async function (e) {
          e.preventDefault();
          ctx.clearNode(stOut);
          stBtn.disabled = true;
          try {
            await ctx.adminCall("POST", "/admin/cases/" + encodeURIComponent(d.id) + "/status", {
              status: stSel.select.value,
              reason: stReason.input.value.trim()
            });
            selectedCaseId = d.id;
            ctx.refresh("blackbox");
          } catch (err) {
            H().errorBox(ctx, stOut, err);
          } finally {
            stBtn.disabled = false;
          }
        });
        box.appendChild(stForm);

        // Attached reports & evidence
        var repBox = ctx.el("div", "split-box");
        repBox.appendChild(ctx.el("h3", "", ctx.labelText("Linked reports & evidence", "ಸಂಬಂಧಿತ ವರದಿಗಳು") + " (" + d.reports.length + ")"));
        d.reports.forEach(function (r) {
          var row = ctx.el("div", "finding-row");
          row.appendChild(ctx.el("div", "audit-top", "[" + r.kind + "] " + r.summary));
          row.appendChild(ctx.el("div", "muted", "Key: " + r.key + " · Added " + ctx.formatDateTime(r.added_at)));
          var ev = r.evidence || {};
          var refs = [];
          if (ev.audit_index !== undefined) refs.push("audit #" + ev.audit_index);
          if (ev.record_hash) refs.push("hash " + H().shortHash(ev.record_hash));
          if (ev.request_id) refs.push("req " + ev.request_id);
          if (ev.transaction_id) refs.push("tx " + ev.transaction_id);
          if (ev.payee) refs.push("payee " + ev.payee);
          if (ev.score !== undefined) refs.push("score " + ev.score);
          if (refs.length) {
            row.appendChild(ctx.el("div", "mono-box", refs.join(" · ")));
          }
          repBox.appendChild(row);
        });

        var existingKeys = {};
        d.reports.forEach(function (r) { existingKeys[r.key] = true; });
        var attachable = flaggable.filter(function (r) { return !existingKeys[r.key]; });
        if (attachable.length) {
          var attForm = ctx.el("form", "");
          var attSel = makeSelect(
            ctx,
            ctx.labelText("Attach another report", "ಇನ್ನೊಂದು ವರದಿ ಸೇರಿಸಿ"),
            attachable.map(function (r) {
              return { value: r.key, label: "[" + r.kind + "] " + r.summary + " (" + r.key.slice(0, 24) + ")" };
            })
          );
          var attReason = H().reasonField(ctx);
          var attBtn = ctx.el("button", "pill pill-muted", ctx.labelText("Attach report", "ವರದಿ ಸೇರಿಸಿ"));
          attBtn.type = "submit";
          var attOut = ctx.el("div", "result-slot");
          attForm.appendChild(attSel.node);
          attForm.appendChild(attReason.node);
          attForm.appendChild(attBtn);
          attForm.appendChild(attOut);
          attForm.addEventListener("submit", async function (e) {
            e.preventDefault();
            ctx.clearNode(attOut);
            attBtn.disabled = true;
            try {
              await ctx.adminCall("POST", "/admin/cases/" + encodeURIComponent(d.id) + "/reports", {
                report_key: attSel.select.value,
                reason: attReason.input.value.trim()
              });
              loadCaseDetail(d.id);
            } catch (err) {
              H().errorBox(ctx, attOut, err);
            } finally {
              attBtn.disabled = false;
            }
          });
          repBox.appendChild(attForm);
        }
        box.appendChild(repBox);

        // Notes
        var noteBox = ctx.el("div", "split-box");
        noteBox.appendChild(ctx.el("h3", "", ctx.labelText("Analyst notes", "ವಿಶ್ಲೇಷಕರ ಟಿಪ್ಪಣಿಗಳು") + " (" + d.notes.length + ")"));
        if (!d.notes.length) {
          noteBox.appendChild(ctx.el("p", "muted", ctx.labelText("No notes yet.", "ಟಿಪ್ಪಣಿಗಳಿಲ್ಲ.")));
        }
        d.notes.forEach(function (n) {
          var row = ctx.el("div", "audit-row");
          row.appendChild(ctx.el("div", "audit-top", n.actor + " · " + ctx.formatDateTime(n.at)));
          row.appendChild(ctx.el("div", "", n.text));
          noteBox.appendChild(row);
        });
        var nForm = ctx.el("form", "");
        var nWrap = ctx.el("div", "control-group");
        nWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("Add note (1-2000 chars)", "ಟಿಪ್ಪಣಿ ಸೇರಿಸಿ")));
        var nTa = ctx.el("textarea", "text-input");
        nTa.rows = 2;
        nTa.maxLength = 2000;
        nTa.placeholder = ctx.labelText("Record analyst findings...", "ಟಿಪ್ಪಣಿ ಬರೆಯಿರಿ...");
        nWrap.appendChild(nTa);
        var nReason = H().reasonField(ctx);
        var nBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Add note", "ಟಿಪ್ಪಣಿ ಸೇರಿಸಿ"));
        nBtn.type = "submit";
        var nOut = ctx.el("div", "result-slot");
        nForm.appendChild(nWrap);
        nForm.appendChild(nReason.node);
        nForm.appendChild(nBtn);
        nForm.appendChild(nOut);
        nForm.addEventListener("submit", async function (e) {
          e.preventDefault();
          ctx.clearNode(nOut);
          nBtn.disabled = true;
          try {
            await ctx.adminCall("POST", "/admin/cases/" + encodeURIComponent(d.id) + "/notes", {
              text: nTa.value.trim(),
              reason: nReason.input.value.trim()
            });
            loadCaseDetail(d.id);
          } catch (err) {
            H().errorBox(ctx, nOut, err);
          } finally {
            nBtn.disabled = false;
          }
        });
        noteBox.appendChild(nForm);
        box.appendChild(noteBox);

        // Complete case history
        var histBox = ctx.el("div", "split-box");
        histBox.appendChild(ctx.el("h3", "", ctx.labelText("Case audit history", "ಪ್ರಕರಣ ಆಡಿಟ್ ಇತಿಹಾಸ") + " (" + d.history.length + ")"));
        var histList = ctx.el("div", "audit-list");
        d.history.forEach(function (h) {
          var row = ctx.el("div", "audit-row");
          row.appendChild(ctx.el("div", "audit-top", "#" + h.idx + " · " + h.action + " · " + h.actor));
          row.appendChild(ctx.el("div", "muted", ctx.formatDateTime(h.at) + " · “" + h.reason + "”"));
          histList.appendChild(row);
        });
        histBox.appendChild(histList);
        box.appendChild(histBox);

        detailHost.appendChild(box);
      } catch (err) {
        ctx.clearNode(detailHost);
        H().errorBox(ctx, detailHost, err);
      }
    }

    if (selectedCaseId && casesList.some(function (c) { return c.id === selectedCaseId; })) {
      loadCaseDetail(selectedCaseId);
    } else if (casesList.length) {
      loadCaseDetail(casesList[0].id);
    }

    H().renderAuditList(ctx, panel, "cases", ctx.labelText("Recent case audit", "ಇತ್ತೀಚಿನ ಪ್ರಕರಣ ಆಡಿಟ್"));
  }

  var selectedCaseId = null;

  // ---------- Black Box → Learning ----------

  async function renderLearning(panel, ctx) {
    panel.appendChild(
      H().note(
        ctx,
        ctx.labelText(
          "Analyst labels measure accuracy on past observations only. Labels never retrain models or change gateway checks.",
          "ವಿಶ್ಲೇಷಕರ ಲೇಬಲ್‌ಗಳು ಹಿಂದಿನ ದಾಖಲೆಗಳ ನಿಖರತೆಯನ್ನು ಮಾತ್ರ ಅಳೆಯುತ್ತವೆ; ಗೇಟ್‌ವೇ ನಿಯಮಗಳನ್ನು ಬದಲಾಯಿಸುವುದಿಲ್ಲ."
        )
      )
    );

    if (!ctx.isAdmin()) {
      adminLockedView(panel, ctx, "labels", ctx.labelText("Label audit", "ಲೇಬಲ್ ಅಡ್ಮಿನ್ ಆಡಿಟ್"));
      return;
    }

    var statusMsg = ctx.el("p", "muted", ctx.labelText("Loading learning metrics…", "ಮಾಹಿತಿ ಲೋಡ್ ಆಗುತ್ತಿದೆ…"));
    panel.appendChild(statusMsg);

    var data, reports;
    try {
      var res = await Promise.all([ctx.adminCall("GET", "/admin/learning"), ctx.adminCall("GET", "/admin/reports")]);
      data = res[0];
      reports = (res[1] && res[1].reports) || [];
      statusMsg.remove();
    } catch (err) {
      statusMsg.remove();
      H().errorBox(ctx, panel, err);
      return;
    }

    // Metrics summary
    var mCard = ctx.el("div", "control-panel");
    mCard.appendChild(ctx.el("h3", "", ctx.labelText("Labelled observation metrics", "ಲೇಬಲ್ ಮಾಡಿದ ಮಾಪನಗಳು")));
    var grid = ctx.el("div", "ov-grid");
    [
      [ctx.labelText("Labelled", "ಒಟ್ಟು ಲೇಬಲ್"), String(data.label_count || 0), ""],
      [ctx.labelText("Precision", "ನಿಖರತೆ"), formatPct(data.precision), "ok"],
      [ctx.labelText("Recall", "ಪುನಃಪಡೆಯುವಿಕೆ"), formatPct(data.recall), "ok"],
      [ctx.labelText("Retraining", "ಮರುತರಬೇತಿ"), data.retraining ? "ON" : "OFF (deterministic)", ""]
    ].forEach(function (item) {
      var st = ctx.el("div", "ov-stat " + item[2]);
      st.appendChild(ctx.el("span", "ov-value", item[1]));
      st.appendChild(ctx.el("span", "ov-label", item[0]));
      grid.appendChild(st);
    });
    mCard.appendChild(grid);
    var c = data.counts || {};
    mCard.appendChild(
      ctx.el(
        "p",
        "muted section-note",
        "TP " + (c.tp || 0) + " · TN " + (c.tn || 0) + " · FP " + (c.fp || 0) + " · FN " + (c.fn || 0) + " · " + (data.scope || "")
      )
    );
    panel.appendChild(mCard);

    // Models & engines
    var modCard = ctx.el("div", "control-panel");
    modCard.appendChild(ctx.el("h3", "", ctx.labelText("Models & deterministic engines", "ಮಾದರಿಗಳು ಮತ್ತು ಎಂಜಿನ್‌ಗಳು")));
    var models = data.models || {};
    var kv = ctx.el("dl", "kv-list");
    [
      ["Ollama", models.ollama_reachable ? "Reachable" : "Not reachable"],
      ["Agent model", models.agent ? models.agent.name + (models.agent.available ? " (available)" : " (not pulled)") : "-"],
      ["Guardian model", models.guardian ? models.guardian.name + (models.guardian.available ? " (available)" : " (not pulled)") : "-"],
      ["Pulled models", (models.pulled_models && models.pulled_models.length) ? models.pulled_models.join(", ") : "None"],
      ["Deterministic engines", (models.deterministic_engines || []).join(" · ") || "-"]
    ].forEach(function (pair) {
      kv.appendChild(ctx.el("dt", "", pair[0]));
      kv.appendChild(ctx.el("dd", "", pair[1]));
    });
    modCard.appendChild(kv);
    panel.appendChild(modCard);

    // Label an observation
    var labellable = reports.filter(function (r) {
      return r.predicted !== "pending";
    });
    var lCard = ctx.el("div", "control-panel");
    lCard.appendChild(ctx.el("h3", "", ctx.labelText("Label an observation", "ದಾಖಲೆಗೆ ಲೇಬಲ್ ನೀಡಿ")));
    if (!labellable.length) {
      lCard.appendChild(H().note(ctx, ctx.labelText("No completed observations to label yet.", "ಲೇಬಲ್ ಮಾಡಲು ದಾಖಲೆಗಳಿಲ್ಲ.")));
    } else {
      var lForm = ctx.el("form", "");
      var rSel = makeSelect(
        ctx,
        ctx.labelText("Observation", "ದಾಖಲೆ"),
        labellable.map(function (r) {
          return {
            value: r.key,
            label: "[" + r.kind + " · predicted " + r.predicted + "] " + r.summary
          };
        })
      );
      lForm.appendChild(rSel.node);

      var lWrap = ctx.el("div", "control-group");
      lWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("Analyst classification", "ವರ್ಗೀಕರಣ")));
      var lSel = ctx.el("select", "select-input");
      lWrap.appendChild(lSel);
      lForm.appendChild(lWrap);

      function syncLabelOptions() {
        ctx.clearNode(lSel);
        var current = labellable.filter(function (r) { return r.key === rSel.select.value; })[0];
        var pred = current ? current.predicted : "positive";
        var opts = [{ value: "correct", label: pred === "positive" ? "correct (True Positive)" : "correct (True Negative)" }];
        if (pred === "positive") {
          opts.push({ value: "false_positive", label: "false_positive (Flagged safe activity)" });
        } else {
          opts.push({ value: "false_negative", label: "false_negative (Missed fraud)" });
        }
        opts.forEach(function (o) {
          var node = ctx.el("option", "", o.label);
          node.value = o.value;
          lSel.appendChild(node);
        });
      }
      rSel.select.addEventListener("change", syncLabelOptions);
      syncLabelOptions();

      var lReason = H().reasonField(ctx);
      lForm.appendChild(lReason.node);

      var lBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Save label", "ಲೇಬಲ್ ಉಳಿಸಿ"));
      lBtn.type = "submit";
      lForm.appendChild(lBtn);

      var lOut = ctx.el("div", "result-slot");
      lForm.appendChild(lOut);

      lForm.addEventListener("submit", async function (e) {
        e.preventDefault();
        ctx.clearNode(lOut);
        lBtn.disabled = true;
        try {
          await ctx.adminCall("POST", "/admin/labels", {
            report_key: rSel.select.value,
            label: lSel.value,
            reason: lReason.input.value.trim()
          });
          ctx.refresh("blackbox");
        } catch (err) {
          H().errorBox(ctx, lOut, err);
        } finally {
          lBtn.disabled = false;
        }
      });
      lCard.appendChild(lForm);
    }
    panel.appendChild(lCard);

    // Stored labels
    var storedCard = ctx.el("div", "control-panel");
    var labelsList = data.labels || [];
    storedCard.appendChild(ctx.el("h3", "", ctx.labelText("Stored labels", "ಉಳಿಸಿದ ಲೇಬಲ್‌ಗಳು") + " (" + labelsList.length + ")"));
    if (!labelsList.length) {
      storedCard.appendChild(ctx.el("p", "muted", ctx.labelText("No labels stored yet.", "ಇನ್ನೂ ಯಾವುದೇ ಲೇಬಲ್ ಇಲ್ಲ.")));
    } else {
      labelsList.forEach(function (item) {
        var row = ctx.el("div", "audit-row");
        row.appendChild(ctx.el("div", "audit-top", item.label + " · predicted " + item.predicted + " · " + item.target_kind));
        row.appendChild(ctx.el("div", "muted", item.target_key + " · " + ctx.formatDateTime(item.at) + " · “" + item.note + "”"));
        storedCard.appendChild(row);
      });
    }
    panel.appendChild(storedCard);

    H().renderAuditList(ctx, panel, "labels", ctx.labelText("Recent label audit", "ಇತ್ತೀಚಿನ ಲೇಬಲ್ ಆಡಿಟ್"));
  }

  // ---------- Watch detail drawer hook ----------

  window.DWARAPALA_REPORT_HOOK = function (host, ctx, info) {
    if (!info || !info.report_key) {
      return;
    }
    var box = ctx.el("div", "split-box");
    box.appendChild(ctx.el("h3", "", ctx.labelText("Case & analyst review", "ಪ್ರಕರಣ ಮತ್ತು ವಿಶ್ಲೇಷಣೆ")));
    if (!ctx.isAdmin()) {
      box.appendChild(H().adminOnlyNote(ctx));
      var link = ctx.el("a", "pill pill-gold", ctx.labelText("Open Admin settings", "ಅಡ್ಮಿನ್ ಸೆಟ್ಟಿಂಗ್ಸ್ ತೆರೆಯಿರಿ"));
      link.href = "#settings/admin";
      box.appendChild(link);
      host.appendChild(box);
      return;
    }

    var reason = H().reasonField(ctx);
    box.appendChild(reason.node);

    var row = ctx.el("div", "chip-row");
    var out = ctx.el("div", "result-slot");

    if (info.verdict !== "AUTHORIZED") {
      var caseBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Open case", "ಪ್ರಕರಣ ತೆರೆಯಿರಿ"));
      caseBtn.type = "button";
      caseBtn.addEventListener("click", async function () {
        ctx.clearNode(out);
        caseBtn.disabled = true;
        try {
          var created = await ctx.adminCall("POST", "/admin/cases", {
            title: String(info.summary || "Decision review").slice(0, 160),
            report_key: info.report_key,
            reason: reason.input.value.trim()
          });
          selectedCaseId = created.id;
          var card = ctx.el("div", "result-card");
          card.appendChild(ctx.el("span", "", "Created " + created.id + " · "));
          var go = ctx.el("a", "pill pill-gold", "View in Black Box");
          go.href = "#blackbox/cases";
          card.appendChild(go);
          out.appendChild(card);
        } catch (err) {
          H().errorBox(ctx, out, err);
        } finally {
          caseBtn.disabled = false;
        }
      });
      row.appendChild(caseBtn);
    }

    if (info.verdict !== "PENDING_APPROVAL") {
      var correctBtn = ctx.el("button", "pill pill-muted", ctx.labelText("Label: Correct", "ಸರಿ"));
      correctBtn.type = "button";
      var altLabel = info.verdict === "BLOCKED" ? "false_positive" : "false_negative";
      var altText = info.verdict === "BLOCKED" ? ctx.labelText("False positive", "ತಪ್ಪು ಎಚ್ಚರಿಕೆ") : ctx.labelText("False negative", "ತಪ್ಪಿದ ವಂಚನೆ");
      var altBtn = ctx.el("button", "pill pill-muted", altText);
      altBtn.type = "button";

      async function sendLabel(labelVal) {
        ctx.clearNode(out);
        correctBtn.disabled = true;
        altBtn.disabled = true;
        try {
          await ctx.adminCall("POST", "/admin/labels", {
            report_key: info.report_key,
            label: labelVal,
            reason: reason.input.value.trim()
          });
          out.appendChild(ctx.el("div", "result-card", "Saved label: " + labelVal));
        } catch (err) {
          H().errorBox(ctx, out, err);
        } finally {
          correctBtn.disabled = false;
          altBtn.disabled = false;
        }
      }
      correctBtn.addEventListener("click", function () { sendLabel("correct"); });
      altBtn.addEventListener("click", function () { sendLabel(altLabel); });
      row.appendChild(correctBtn);
      row.appendChild(altBtn);
    }

    box.appendChild(row);
    box.appendChild(out);
    host.appendChild(box);
  };

  window.DWARAPALA_SECTIONS = window.DWARAPALA_SECTIONS || {};
  window.DWARAPALA_BLACKBOX_SUMMARY = function (api, formatInr, formatTime) {
    var protection = document.getElementById("bb-protection");
    var payments = document.getElementById("bb-payments");
    var security = document.getElementById("bb-security");
    function append(parent, tag, text, cls) {
      var node = document.createElement(tag);
      node.textContent = text;
      if (cls) node.className = cls;
      parent.appendChild(node);
      return node;
    }
    api("GET", "/demo/blackbox/protection").then(function (data) {
      protection.replaceChildren();
      append(protection, "h3", "Money protected");
      if (!data.ok) {
        append(protection, "p", "Estimates unavailable without a verified audit chain.", "muted");
        return;
      }
      append(protection, "p", formatInr(data.estimated_exposure_paise) + " estimated financial exposure prevented", "result-headline");
      append(protection, "p", data.blocked_count + " suspicious transactions blocked · " + data.merchant_payee_count + " merchant or payee threats");
      append(protection, "p", "This estimate includes sandbox and Test Mode decisions. Each verified blocked request is counted once by its first applicable fraud category. Confirmed financial savings are unverified.", "muted");
      var categories = append(protection, "ul", "");
      data.categories.forEach(function (category) {
        append(categories, "li", category.category + " · " +
          category.count + " blocked · " + formatInr(category.amount_paise));
      });
      if (!data.events.length) return;
      var details = append(protection, "details", "");
      append(details, "summary", "Supporting audit decisions");
      var list = append(details, "ul", "");
      data.events.forEach(function (entry) {
        var item = append(list, "li", "");
        var button = append(item, "button", "Decision #" + entry.index, "secondary-btn");
        button.type = "button";
        button.addEventListener("click", function () { window.DWARAPALA_WATCH.openDetail(entry.index); });
        append(item, "p", formatInr(entry.amount_paise) + " · " + entry.category + " · " + entry.merchant_id +
          " · " + entry.payee_vpa + " · " + formatTime(entry.decided_at), "muted");
        append(item, "code", entry.record_hash, "hash-code");
      });
    }).catch(function () { protection.textContent = "Protection summary unavailable."; });

    api("GET", "/demo/blackbox/payments").then(function (data) {
      payments.replaceChildren();
      append(payments, "h3", "Razorpay Test Mode lifecycle");
      if (!data.ok) {
        append(payments, "p", "A verified payment journal is unavailable.", "muted");
        return;
      }
      if (!data.events.length) {
        append(payments, "p", "No Razorpay Test Mode events recorded.", "muted");
        return;
      }
      var list = append(payments, "ul", "");
      data.events.forEach(function (event) {
        var item = append(list, "li", "");
        append(item, "p", "#" + event.idx + " · " + event.after.status + " · " +
          formatInr(event.after.amount_paise) + " · " + event.reason + " · " + formatTime(event.at));
        append(item, "p", event.after.transaction_id + " · gateway decision #" + event.after.gateway_index, "muted");
        append(item, "code", event.after.gateway_hash, "hash-code").title = "Gateway decision hash";
        append(item, "br", "");
        append(item, "code", event.record_hash, "hash-code").title = "Provider journal event hash";
      });
    }).catch(function () { payments.textContent = "Payment journal unavailable."; });

    if (security) {
      api("GET", "/demo/blackbox/security").then(function (data) {
        security.replaceChildren();
        append(security, "h3", "Pre-execution security blocks");
        if (!data.ok) {
          append(security, "p", "A verified security audit log is unavailable.", "muted");
          return;
        }
        var events = Array.isArray(data.events) ? data.events : [];
        if (!events.length) {
          append(security, "p", "No pre-execution data-disclosure blocks recorded.", "muted");
          return;
        }
        var list = append(security, "ul", "");
        events.forEach(function (event) {
          var meta = event.after || event;
          var item = append(list, "li", "");
          var attackType = meta.attack_type || "data_exfiltration";
          var blockedAction = meta.blocked_action || "unauthorized data disclosure";
          var when = event.at || event.time || "";
          var prefix = typeof event.idx === "number" ? ("#" + event.idx + " · ") : "";
          append(
            item,
            "p",
            prefix + attackType + " · " + blockedAction + (when ? " · " + formatTime(when) : "")
          );
          if (event.reason) {
            append(item, "p", event.reason, "muted");
          }
          var detailParts = [];
          if (meta.recipient) detailParts.push("Target: " + meta.recipient);
          detailParts.push("Data transmitted: " + (meta.transmitted ? "yes" : "none"));
          if (meta.payment_marked_fraudulent === false) {
            detailParts.push("Merchant payment kept separate");
          }
          append(item, "p", detailParts.join(" · "), "muted");
          var hashVal = event.record_hash || event.audit_hash;
          if (hashVal) {
            append(item, "code", hashVal, "hash-code").title = "Black Box security audit hash";
          }
        });
      }).catch(function () { security.textContent = "Pre-execution security log unavailable."; });
    }
  };
  window.DWARAPALA_SECTIONS.blackbox = [
    { id: "cases", en: "Cases", kn: "ಪ್ರಕರಣಗಳು", render: renderCases },
    { id: "learning", en: "Learning", kn: "ಕಲಿಕೆ", render: renderLearning }
  ];
})();
