/* Dwarapala v1.1 — Settings: System Status (#settings/status), Export JSON & Admin Reset (inside #settings/admin).
 * Uses /admin/system-status, /admin/export, /admin/reset.
 * All API text is rendered with textContent (ctx.el), never innerHTML.
 */
(function () {
  "use strict";

  function H() {
    return window.DWARAPALA_SECTION_HELPERS;
  }

  // ---------- Settings → System Status ----------

  async function renderStatus(panel, ctx) {
    var headRow = ctx.el("div", "row-between");
    headRow.appendChild(ctx.el("h3", "", ctx.labelText("System status", "ಸಿಸ್ಟಂ ಸ್ಥಿತಿ")));
    var refreshBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Refresh", "ನವೀಕರಿಸಿ"));
    refreshBtn.type = "button";
    refreshBtn.addEventListener("click", function () {
      ctx.refresh("settings");
    });
    headRow.appendChild(refreshBtn);
    panel.appendChild(headRow);

    if (!ctx.isAdmin()) {
      panel.appendChild(H().adminOnlyNote(ctx));
      var link = ctx.el("a", "pill pill-gold", ctx.labelText("Unlock Admin mode", "ಅಡ್ಮಿನ್ ಮೋಡ್ ತೆರೆಯಿರಿ"));
      link.href = "#settings/admin";
      panel.appendChild(link);
      return;
    }

    var loading = ctx.el("p", "muted", ctx.labelText("Checking system health…", "ಸ್ಥಿತಿ ಪರಿಶೀಲಿಸಲಾಗುತ್ತಿದೆ…"));
    panel.appendChild(loading);

    var s;
    try {
      s = await ctx.adminCall("GET", "/admin/system-status");
      loading.remove();
    } catch (err) {
      loading.remove();
      H().errorBox(ctx, panel, err);
      return;
    }

    var grid = ctx.el("div", "ov-grid");
    var bb = s.blackbox || {};
    var mldsa = s.ml_dsa || {};
    var models = s.models || {};
    [
      ["Gateway", (s.gateway && s.gateway.status) || "-", s.gateway && s.gateway.trusted_registry_loaded ? "ok" : "warn"],
      ["Sandbox", ((s.sandbox && s.sandbox.status) || "-") + " · " + ((s.sandbox && s.sandbox.transactions) || 0) + " tx", "ok"],
      ["Black Box", (bb.ok ? "Intact" : "Tampered") + " · " + (bb.count || 0), bb.ok ? "ok" : "bad"],
      ["ML-DSA self-test", (mldsa.ok ? "Passed" : "Failed") + " (" + (mldsa.elapsed_ms || 0) + " ms)", mldsa.ok ? "ok" : "bad"]
    ].forEach(function (item) {
      var card = ctx.el("div", "ov-stat " + item[2]);
      card.appendChild(ctx.el("span", "ov-value", item[1]));
      card.appendChild(ctx.el("span", "ov-label", item[0]));
      grid.appendChild(card);
    });
    panel.appendChild(grid);

    var detailCard = ctx.el("div", "control-panel");
    detailCard.appendChild(ctx.el("h3", "", ctx.labelText("Components & integrations", "ಘಟಕಗಳು ಮತ್ತು ಸಂಪರ್ಕಗಳು")));
    var kv = ctx.el("dl", "kv-list");
    [
      ["Ollama", models.ollama_reachable ? "Reachable" : "Not reachable"],
      ["Pulled models", (models.pulled_models && models.pulled_models.length) ? models.pulled_models.join(", ") : "None"],
      ["Agent model", models.agent ? models.agent.name + (models.agent.available ? " (available)" : " (unavailable)") : "-"],
      ["Guardian model", models.guardian ? models.guardian.name + (models.guardian.available ? " (available)" : " (unavailable)") : "-"],
      ["Model providers", s.model_providers ? (s.model_providers.agent + " / " + s.model_providers.guardian) : "-"],
      ["Telegram", (s.telegram && s.telegram.status) + (s.telegram && s.telegram.last_poll ? " · last poll " + ctx.formatDateTime(s.telegram.last_poll) : "")],
      ["Razorpay", (s.razorpay && s.razorpay.status) + " (" + (s.razorpay && s.razorpay.mode) + ", remote checked: " + String(Boolean(s.razorpay && s.razorpay.remote_checked)) + ")"],
      ["MCP Agent Door", (s.mcp && s.mcp.status) || "-"],
      ["Uptime", String(s.uptime_seconds || 0) + " s"],
      ["Requests / Errors", String(s.requests || 0) + " / " + String(s.errors || 0)],
      ["Checked at", ctx.formatDateTime(s.checked_at)]
    ].forEach(function (pair) {
      kv.appendChild(ctx.el("dt", "", pair[0]));
      kv.appendChild(ctx.el("dd", "", String(pair[1] === undefined || pair[1] === null ? "-" : pair[1])));
    });
    detailCard.appendChild(kv);
    panel.appendChild(detailCard);

    var errCard = ctx.el("div", "control-panel");
    var errs = s.recent_errors || [];
    errCard.appendChild(ctx.el("h3", "", ctx.labelText("Sanitized recent errors", "ಇತ್ತೀಚಿನ ದೋಷಗಳು") + " (" + errs.length + ")"));
    if (!errs.length) {
      errCard.appendChild(ctx.el("p", "muted", ctx.labelText("No errors recorded in this process.", "ಯಾವುದೇ ದೋಷಗಳಿಲ್ಲ.")));
    } else {
      errs.forEach(function (e) {
        errCard.appendChild(
          ctx.el("div", "audit-row", ctx.formatDateTime(e.at) + " · HTTP " + e.status + " · " + e.route + " · " + e.message)
        );
      });
    }
    panel.appendChild(errCard);
  }

  // ---------- Settings → Admin extras: Export & Admin Reset ----------

  function renderAdminExtras(box, ctx) {
    // Export JSON
    var expBox = ctx.el("div", "split-box");
    expBox.appendChild(ctx.el("h3", "", ctx.labelText("Export admin records (JSON)", "ಅಡ್ಮಿನ್ ದಾಖಲೆ ರಫ್ತು (JSON)")));
    expBox.appendChild(
      H().note(
        ctx,
        ctx.labelText(
          "Exports cases, analyst labels, administrative audit log and verification state. Secrets are redacted and never exported.",
          "ಪ್ರಕರಣಗಳು, ಲೇಬಲ್‌ಗಳು ಮತ್ತು ಅಡ್ಮಿನ್ ಆಡಿಟ್ ರಫ್ತು ಮಾಡುತ್ತದೆ. ರಹಸ್ಯ ಕೀಗಳನ್ನು ಎಂದಿಗೂ ರಫ್ತು ಮಾಡುವುದಿಲ್ಲ."
        )
      )
    );
    var expBtn = ctx.el("button", "pill pill-gold", ctx.labelText("Download JSON export", "JSON ಡೌನ್‌ಲೋಡ್ ಮಾಡಿ"));
    expBtn.type = "button";
    var expOut = ctx.el("div", "result-slot");
    expBtn.addEventListener("click", async function () {
      ctx.clearNode(expOut);
      expBtn.disabled = true;
      try {
        var data = await ctx.adminCall("GET", "/admin/export");
        var jsonText = JSON.stringify(data, null, 2);
        var blob = new Blob([jsonText], { type: "application/json" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = "dwarapala-admin-export.json";
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);

        var verify = data.admin_audit_verify || {};
        expOut.appendChild(
          ctx.el(
            "div",
            "result-card",
            "Exported " + (data.cases || []).length + " case(s), " + (data.labels || []).length +
              " label(s), " + (data.admin_audit || []).length + " audit entry(ies) · chain " +
              (verify.ok ? "intact" : "tampered")
          )
        );
      } catch (err) {
        H().errorBox(ctx, expOut, err);
      } finally {
        expBtn.disabled = false;
      }
    });
    expBox.appendChild(expBtn);
    expBox.appendChild(expOut);
    box.appendChild(expBox);

    // Admin Reset
    var rstBox = ctx.el("div", "split-box");
    rstBox.appendChild(ctx.el("h3", "", ctx.labelText("Admin reset", "ಅಡ್ಮಿನ್ ಮರುಹೊಂದಣೆ")));
    rstBox.appendChild(
      H().note(
        ctx,
        ctx.labelText(
          "Clears cases, labels, stored evidence and QR history. Preserves the Black Box audit chain, admin audit log, thresholds, trusted overlays, mandates and payment state.",
          "ಪ್ರಕರಣಗಳು, ಲೇಬಲ್‌ಗಳು ಮತ್ತು QR ಇತಿಹಾಸವನ್ನು ತೆರವುಗೊಳಿಸುತ್ತದೆ. ಬ್ಲ್ಯಾಕ್ ಬಾಕ್ಸ್ ಆಡಿಟ್, ಮಿತಿಗಳು, ವಿಶ್ವಾಸಾರ್ಹ ಪಟ್ಟಿ ಮತ್ತು ಮ್ಯಾಂಡೇಟ್‌ಗಳನ್ನು ಉಳಿಸುತ್ತದೆ."
        )
      )
    );
    var rstForm = ctx.el("form", "");
    var rstReason = H().reasonField(ctx);
    rstForm.appendChild(rstReason.node);
    var rstBtn = ctx.el("button", "danger-btn", ctx.labelText("Reset admin workspace", "ಅಡ್ಮಿನ್ ಡೇಟಾ ಮರುಹೊಂದಿಸಿ"));
    rstBtn.type = "submit";
    rstForm.appendChild(rstBtn);
    var rstOut = ctx.el("div", "result-slot");
    rstForm.appendChild(rstOut);
    rstForm.addEventListener("submit", async function (e) {
      e.preventDefault();
      ctx.clearNode(rstOut);
      rstBtn.disabled = true;
      try {
        var res = await ctx.adminCall("POST", "/admin/reset", {
          reason: rstReason.input.value.trim()
        });
        rstReason.input.value = "";
        rstOut.appendChild(
          ctx.el(
            "div",
            "result-card",
            "Reset completed (audit #" + res.audit_index + "). Cleared: " + (res.reset || []).join(", ") +
              ". Preserved: " + (res.preserved || []).join(", ") + "."
          )
        );
      } catch (err) {
        H().errorBox(ctx, rstOut, err);
      } finally {
        rstBtn.disabled = false;
      }
    });
    rstBox.appendChild(rstForm);
    box.appendChild(rstBox);
  }

  window.DWARAPALA_ADMIN_EXTRAS = window.DWARAPALA_ADMIN_EXTRAS || [];
  window.DWARAPALA_ADMIN_EXTRAS.push(renderAdminExtras);

  window.DWARAPALA_SECTIONS = window.DWARAPALA_SECTIONS || {};
  window.DWARAPALA_SECTIONS.settings = window.DWARAPALA_SECTIONS.settings || [];
  window.DWARAPALA_SECTIONS.settings.push({
    id: "status",
    en: "System Status",
    kn: "ಸಿಸ್ಟಂ ಸ್ಥಿತಿ",
    render: renderStatus
  });
})();
