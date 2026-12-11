/* Dwarapala v1.1 — Spending Limits: Risk Thresholds (#limits/thresholds) and Trusted Lists & Rules (#limits/trusted).
 * Uses /admin/thresholds* and /admin/trusted*.
 * All API text is rendered with textContent (ctx.el), never innerHTML.
 */
(function () {
  "use strict";

  function H() {
    return window.DWARAPALA_SECTION_HELPERS;
  }

  var THRESHOLD_META = [
    { key: "check_red_min", label: "Check Before Pay: red from score", step: "1" },
    { key: "check_amber_min", label: "Check Before Pay: amber from score", step: "1" },
    { key: "shield_cutoff", label: "Kannada Shield cut-off (0.20 - 0.80)", step: "0.05" },
    { key: "family_approval_paise", label: "Default family approval above (paise)", step: "1000" },
    { key: "default_speed_limit", label: "Default speed limit (payments / 10 min, blank = none)", step: "1", nullable: true }
  ];

  function adminLockedView(panel, ctx, target, title) {
    panel.appendChild(H().adminOnlyNote(ctx));
    var link = ctx.el("a", "pill pill-gold", ctx.labelText("Unlock Admin in Settings", "ಸೆಟ್ಟಿಂಗ್ಸ್‌ನಲ್ಲಿ ಅಡ್ಮಿನ್ ತೆರೆಯಿರಿ"));
    link.href = "#settings/admin";
    panel.appendChild(link);
    H().renderAuditList(ctx, panel, target, title);
  }

  // ---------- Spending Limits → Risk Thresholds ----------

  async function renderThresholds(panel, ctx) {
    panel.appendChild(
      H().note(
        ctx,
        ctx.labelText(
          "Demo-side risk thresholds only. The 13 gateway checks cannot be modified, reordered or disabled here.",
          "ಇವು ಡೆಮೊ ಅಪಾಯ ಮಿತಿಗಳು ಮಾತ್ರ. 13 ಗೇಟ್‌ವೇ ಪರಿಶೀಲನೆಗಳನ್ನು ಇಲ್ಲಿ ಬದಲಾಯಿಸಲು ಅಥವಾ ನಿಲ್ಲಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ."
        )
      )
    );

    if (!ctx.isAdmin()) {
      adminLockedView(panel, ctx, "thresholds", ctx.labelText("Threshold admin audit", "ಮಿತಿ ಅಡ್ಮಿನ್ ಆಡಿಟ್"));
      return;
    }

    var loading = ctx.el("p", "muted", ctx.labelText("Loading thresholds…", "ಮಿತಿಗಳನ್ನು ಲೋಡ್ ಮಾಡಲಾಗುತ್ತಿದೆ…"));
    panel.appendChild(loading);

    var data, sug;
    try {
      var res = await Promise.all([
        ctx.adminCall("GET", "/admin/thresholds"),
        ctx.adminCall("GET", "/admin/thresholds/suggestions")
      ]);
      data = res[0];
      sug = res[1];
      loading.remove();
    } catch (err) {
      loading.remove();
      H().errorBox(ctx, panel, err);
      return;
    }

    var values = data.values || {};
    var bounds = data.bounds || {};
    var suggested = (sug && sug.suggested) || {};

    var formCard = ctx.el("div", "control-panel");
    formCard.appendChild(ctx.el("h3", "", ctx.labelText("Risk thresholds", "ಅಪಾಯ ಮಿತಿಗಳು")));
    var form = ctx.el("form", "");
    var inputs = {};

    THRESHOLD_META.forEach(function (meta) {
      var b = bounds[meta.key] || [];
      var wrap = ctx.el("div", "control-group");
      var hint = b.length === 2 ? " [" + b[0] + " .. " + b[1] + "]" : "";
      wrap.appendChild(ctx.el("label", "control-label", meta.label + hint));
      var input = ctx.el("input", "text-input");
      input.type = "number";
      input.step = meta.step;
      if (b.length === 2) {
        input.min = String(b[0]);
        input.max = String(b[1]);
      }
      var cur = values[meta.key];
      input.value = cur === null || cur === undefined ? "" : String(cur);
      if (meta.nullable) {
        input.placeholder = "None (no default speed limit)";
      }
      inputs[meta.key] = input;
      wrap.appendChild(input);
      form.appendChild(wrap);
    });

    var reason = H().reasonField(ctx);
    form.appendChild(reason.node);

    var btnRow = ctx.el("div", "chip-row");
    var sugBtn = ctx.el("button", "pill pill-muted", ctx.labelText("Load stricter suggestions", "ಕಠಿಣ ಸಲಹೆಗಳನ್ನು ತುಂಬಿ"));
    sugBtn.type = "button";
    sugBtn.addEventListener("click", function () {
      THRESHOLD_META.forEach(function (meta) {
        var sv = suggested[meta.key];
        inputs[meta.key].value = sv === null || sv === undefined ? "" : String(sv);
      });
    });

    var saveBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Save thresholds", "ಮಿತಿಗಳನ್ನು ಉಳಿಸಿ"));
    saveBtn.type = "submit";
    btnRow.appendChild(saveBtn);
    btnRow.appendChild(sugBtn);
    form.appendChild(btnRow);

    if (sug && sug.basis) {
      form.appendChild(H().note(ctx, sug.basis + " (applied: " + String(Boolean(sug.applied)) + ")"));
    }

    var out = ctx.el("div", "result-slot");
    form.appendChild(out);

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      ctx.clearNode(out);
      saveBtn.disabled = true;
      try {
        var changes = {};
        THRESHOLD_META.forEach(function (meta) {
          var raw = inputs[meta.key].value.trim();
          if (meta.nullable && raw === "") {
            changes[meta.key] = null;
          } else if (meta.key === "shield_cutoff") {
            changes[meta.key] = Number(raw);
          } else {
            changes[meta.key] = Number(raw);
          }
        });
        var saved = await ctx.adminCall("POST", "/admin/thresholds", {
          changes: changes,
          reason: reason.input.value.trim()
        });
        var noteText = "Saved thresholds (audit #" + saved.audit_index + ").";
        if (Array.isArray(saved.loosened) && saved.loosened.length) {
          noteText += " Loosened: " + saved.loosened.join(", ") + ".";
        }
        out.appendChild(ctx.el("div", "result-card", noteText));
        ctx.refresh("limits");
      } catch (err) {
        H().errorBox(ctx, out, err);
      } finally {
        saveBtn.disabled = false;
      }
    });

    formCard.appendChild(form);
    panel.appendChild(formCard);

    // Revision history + rollback
    var histCard = ctx.el("div", "control-panel");
    var history = data.history || [];
    histCard.appendChild(ctx.el("h3", "", ctx.labelText("Threshold revision history", "ಮಿತಿ ಬದಲಾವಣೆ ಇತಿಹಾಸ") + " (" + history.length + ")"));
    if (!history.length) {
      histCard.appendChild(ctx.el("p", "muted", ctx.labelText("No threshold changes yet.", "ಇನ್ನೂ ಯಾವುದೇ ಬದಲಾವಣೆ ಇಲ್ಲ.")));
    } else {
      var rbReason = H().reasonField(ctx);
      histCard.appendChild(rbReason.node);
      var rbOut = ctx.el("div", "result-slot");
      histCard.appendChild(rbOut);

      history.forEach(function (entry) {
        var row = ctx.el("div", "audit-row");
        row.appendChild(ctx.el("div", "audit-top", "#" + entry.idx + " · " + entry.action + " · " + entry.actor));
        row.appendChild(ctx.el("div", "muted", ctx.formatDateTime(entry.at) + " · “" + entry.reason + "”"));
        row.appendChild(ctx.el("div", "mono-box", "Before: " + JSON.stringify(entry.before) + "\nAfter: " + JSON.stringify(entry.after)));
        var rbBtn = ctx.el("button", "pill pill-muted", ctx.labelText("Rollback revision #" + entry.idx, "#" + entry.idx + " ಹಿಂದಕ್ಕೆ ಪಡೆಯಿರಿ"));
        rbBtn.type = "button";
        rbBtn.addEventListener("click", async function () {
          ctx.clearNode(rbOut);
          rbBtn.disabled = true;
          try {
            await ctx.adminCall("POST", "/admin/thresholds/rollback", {
              audit_index: entry.idx,
              reason: rbReason.input.value.trim()
            });
            ctx.refresh("limits");
          } catch (err) {
            H().errorBox(ctx, rbOut, err);
          } finally {
            rbBtn.disabled = false;
          }
        });
        row.appendChild(rbBtn);
        histCard.appendChild(row);
      });
    }
    panel.appendChild(histCard);
  }

  // ---------- Spending Limits → Trusted Lists & Rules ----------

  async function renderTrusted(panel, ctx) {
    panel.appendChild(
      H().note(
        ctx,
        ctx.labelText(
          "Trusted-list updates never independently authorize payments. All 13 deterministic gateway checks remain mandatory.",
          "ವಿಶ್ವಾಸಾರ್ಹ ಪಟ್ಟಿ ಬದಲಾವಣೆಗಳು ಸ್ವತಂತ್ರವಾಗಿ ಪಾವತಿಯನ್ನು ಅನುಮತಿಸುವುದಿಲ್ಲ. ಎಲ್ಲಾ 13 ಗೇಟ್‌ವೇ ಪರಿಶೀಲನೆಗಳು ಕಡ್ಡಾಯ."
        )
      )
    );

    if (!ctx.isAdmin()) {
      adminLockedView(panel, ctx, "trusted/", ctx.labelText("Trusted-list admin audit", "ವಿಶ್ವಾಸಾರ್ಹ ಪಟ್ಟಿ ಆಡಿಟ್"));
      return;
    }

    var loading = ctx.el("p", "muted", ctx.labelText("Loading trusted lists and rules…", "ಪಟ್ಟಿಗಳನ್ನು ಲೋಡ್ ಮಾಡಲಾಗುತ್ತಿದೆ…"));
    panel.appendChild(loading);

    var data;
    try {
      data = await ctx.adminCall("GET", "/admin/trusted");
      loading.remove();
    } catch (err) {
      loading.remove();
      H().errorBox(ctx, panel, err);
      return;
    }

    // 1. Read-only 13 gateway checks
    var rulesCard = ctx.el("div", "control-panel");
    rulesCard.appendChild(ctx.el("h3", "", ctx.labelText("13 Gateway Checks (read-only)", "13 ಗೇಟ್‌ವೇ ನಿಯಮಗಳು (ಓದಲು ಮಾತ್ರ)")));
    (data.checks || []).forEach(function (c, idx) {
      var row = ctx.el("div", "finding-row");
      row.appendChild(ctx.el("div", "audit-top", (idx + 1) + ". " + c.check));
      row.appendChild(ctx.el("div", "muted", c.description));
      rulesCard.appendChild(row);
    });
    panel.appendChild(rulesCard);

    // 2. Read-only merchants
    var merchCard = ctx.el("div", "control-panel");
    merchCard.appendChild(ctx.el("h3", "", ctx.labelText("Verified merchant registry (read-only)", "ಪರಿಶೀಲಿಸಿದ ಅಂಗಡಿಗಳು (ಓದಲು ಮಾತ್ರ)")));
    (data.merchants || []).forEach(function (m) {
      merchCard.appendChild(
        ctx.el("div", "finding-row", m.name + " (" + m.merchant_id + ") · " + m.vpa + " · " + (m.verified ? "Verified" : "Unverified"))
      );
    });
    panel.appendChild(merchCard);

    // 3. Flagged VPAs
    var flagCard = ctx.el("div", "control-panel");
    flagCard.appendChild(ctx.el("h3", "", ctx.labelText("Flagged UPI IDs (risk list)", "ಅಪಾಯಕಾರಿ UPI ಪಟ್ಟಿ")));
    var flagChips = ctx.el("div", "chip-row");
    (data.flagged_vpas || []).forEach(function (vpa) {
      flagChips.appendChild(ctx.el("span", "pill", vpa));
    });
    if (!(data.flagged_vpas || []).length) {
      flagChips.appendChild(ctx.el("span", "muted", "None"));
    }
    flagCard.appendChild(flagChips);

    var flagForm = ctx.el("form", "");
    var vpaWrap = ctx.el("div", "control-group");
    vpaWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("UPI ID (VPA)", "UPI ID")));
    var vpaIn = ctx.el("input", "text-input");
    vpaIn.type = "text";
    vpaIn.placeholder = "scammer.vpa@mockupi";
    vpaWrap.appendChild(vpaIn);
    flagForm.appendChild(vpaWrap);

    var opWrap = ctx.el("div", "control-group");
    opWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("Operation", "ಕಾರ್ಯಾಚರಣೆ")));
    var opSel = ctx.el("select", "select-input");
    ["add", "remove"].forEach(function (op) {
      var o = ctx.el("option", "", op);
      o.value = op;
      opSel.appendChild(o);
    });
    opWrap.appendChild(opSel);
    flagForm.appendChild(opWrap);

    var flagReason = H().reasonField(ctx);
    flagForm.appendChild(flagReason.node);
    var flagBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Update flagged VPA", "ಪಟ್ಟಿ ನವೀಕರಿಸಿ"));
    flagBtn.type = "submit";
    flagForm.appendChild(flagBtn);
    var flagOut = ctx.el("div", "result-slot");
    flagForm.appendChild(flagOut);

    flagForm.addEventListener("submit", async function (e) {
      e.preventDefault();
      ctx.clearNode(flagOut);
      flagBtn.disabled = true;
      try {
        await ctx.adminCall("POST", "/admin/trusted/flagged", {
          vpa: vpaIn.value.trim(),
          operation: opSel.value,
          reason: flagReason.input.value.trim()
        });
        ctx.refresh("limits");
      } catch (err) {
        H().errorBox(ctx, flagOut, err);
      } finally {
        flagBtn.disabled = false;
      }
    });
    flagCard.appendChild(flagForm);
    panel.appendChild(flagCard);

    // 4. Price catalogue
    var catCard = ctx.el("div", "control-panel");
    catCard.appendChild(ctx.el("h3", "", ctx.labelText("Trusted price catalogue", "ವಿಶ್ವಾಸಾರ್ಹ ಬೆಲೆ ಪಟ್ಟಿ")));
    var catalog = data.catalog || {};
    Object.keys(catalog).forEach(function (mId) {
      var items = catalog[mId] || {};
      Object.keys(items).forEach(function (itemId) {
        catCard.appendChild(
          ctx.el("div", "finding-row", mId + " · " + itemId + " · " + ctx.formatInr(items[itemId]) + " (" + items[itemId] + " paise)")
        );
      });
    });

    var catForm = ctx.el("form", "");
    var mWrap = ctx.el("div", "control-group");
    mWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("Merchant", "ಅಂಗಡಿ")));
    var mSel = ctx.el("select", "select-input");
    (data.merchants || []).forEach(function (m) {
      var o = ctx.el("option", "", m.name + " (" + m.merchant_id + ")");
      o.value = m.merchant_id;
      mSel.appendChild(o);
    });
    mWrap.appendChild(mSel);
    catForm.appendChild(mWrap);

    var itemWrap = ctx.el("div", "control-group");
    itemWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("Item ID", "ವಸ್ತು ID")));
    var itemIn = ctx.el("input", "text-input");
    itemIn.type = "text";
    itemIn.placeholder = "sz-aeropulse-studio";
    itemWrap.appendChild(itemIn);
    catForm.appendChild(itemWrap);

    var cOpWrap = ctx.el("div", "control-group");
    cOpWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("Operation", "ಕಾರ್ಯಾಚರಣೆ")));
    var cOpSel = ctx.el("select", "select-input");
    ["add", "remove"].forEach(function (op) {
      var o = ctx.el("option", "", op);
      o.value = op;
      cOpSel.appendChild(o);
    });
    cOpWrap.appendChild(cOpSel);
    catForm.appendChild(cOpWrap);

    var priceWrap = ctx.el("div", "control-group");
    priceWrap.appendChild(ctx.el("label", "control-label", ctx.labelText("Price (positive integer paise, e.g. 249900)", "ಬೆಲೆ (ಪೈಸೆಗಳಲ್ಲಿ)")));
    var priceIn = ctx.el("input", "text-input");
    priceIn.type = "number";
    priceIn.min = "1";
    priceIn.step = "1";
    priceIn.placeholder = "249900";
    priceWrap.appendChild(priceIn);
    catForm.appendChild(priceWrap);

    cOpSel.addEventListener("change", function () {
      var isRemove = cOpSel.value === "remove";
      priceIn.disabled = isRemove;
      if (isRemove) {
        priceIn.value = "";
      }
    });

    var catReason = H().reasonField(ctx);
    catForm.appendChild(catReason.node);
    var catBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Update catalogue", "ಬೆಲೆ ಪಟ್ಟಿ ನವೀಕರಿಸಿ"));
    catBtn.type = "submit";
    catForm.appendChild(catBtn);
    var catOut = ctx.el("div", "result-slot");
    catForm.appendChild(catOut);

    catForm.addEventListener("submit", async function (e) {
      e.preventDefault();
      ctx.clearNode(catOut);
      catBtn.disabled = true;
      try {
        var payload = {
          merchant_id: mSel.value,
          item_id: itemIn.value.trim(),
          operation: cOpSel.value,
          reason: catReason.input.value.trim()
        };
        if (cOpSel.value === "add") {
          payload.price_paise = Number(priceIn.value);
        }
        await ctx.adminCall("POST", "/admin/trusted/catalog", payload);
        ctx.refresh("limits");
      } catch (err) {
        H().errorBox(ctx, catOut, err);
      } finally {
        catBtn.disabled = false;
      }
    });
    catCard.appendChild(catForm);
    panel.appendChild(catCard);

    // 5. Audit history
    var histCard = ctx.el("div", "control-panel");
    var hist = data.history || [];
    histCard.appendChild(ctx.el("h3", "", ctx.labelText("Trusted-list audit history", "ವಿಶ್ವಾಸಾರ್ಹ ಪಟ್ಟಿ ಆಡಿಟ್") + " (" + hist.length + ")"));
    if (!hist.length) {
      histCard.appendChild(ctx.el("p", "muted", ctx.labelText("No trusted-list edits yet.", "ಇನ್ನೂ ಯಾವುದೇ ಬದಲಾವಣೆ ಇಲ್ಲ.")));
    } else {
      hist.forEach(function (entry) {
        var row = ctx.el("div", "audit-row");
        row.appendChild(ctx.el("div", "audit-top", "#" + entry.idx + " · " + entry.action + " · " + entry.target));
        row.appendChild(ctx.el("div", "muted", ctx.formatDateTime(entry.at) + " · " + entry.actor + " · “" + entry.reason + "”"));
        histCard.appendChild(row);
      });
    }
    panel.appendChild(histCard);
  }

  window.DWARAPALA_SECTIONS = window.DWARAPALA_SECTIONS || {};
  window.DWARAPALA_SECTIONS.limits = [
    { id: "thresholds", en: "Risk Thresholds", kn: "ಅಪಾಯ ಮಿತಿಗಳು", render: renderThresholds },
    { id: "trusted", en: "Trusted Lists & Rules", kn: "ವಿಶ್ವಾಸಾರ್ಹ ಪಟ್ಟಿ", render: renderTrusted }
  ];
})();
