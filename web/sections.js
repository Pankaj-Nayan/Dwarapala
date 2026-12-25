/* Dwarapala v1.1 sections: extra sub-tabs inside the existing modules.
 *
 * window.DWARAPALA_SECTIONS[moduleId] = [{ id, en, kn, render(panel, ctx) }]
 * The module's existing view is always the default first tab (app.js).
 * All API text is rendered with textContent (ctx.el), never innerHTML.
 */
(function () {
  "use strict";

  var S = {};

  // ---------- shared helpers ----------

  function errorBox(ctx, panel, err) {
    panel.appendChild(ctx.el("div", "result-card", (err && err.message) || String(err)));
  }

  function note(ctx, text) {
    return ctx.el("p", "muted section-note", text);
  }

  function shortHash(h) {
    h = String(h || "");
    return h.length > 16 ? h.slice(0, 8) + "…" + h.slice(-8) : h || "-";
  }

  // Admin audit for one section (read with the demo PIN).
  async function renderAuditList(ctx, host, target, title) {
    var box = ctx.el("div", "split-box doc-panel");
    box.appendChild(ctx.el("h3", "", title || ctx.labelText("Admin audit", "ಅಡ್ಮಿನ್ ಆಡಿಟ್")));
    host.appendChild(box);
    try {
      var data = await ctx.apiCall("GET", "/demo/admin-audit?limit=20&target=" + encodeURIComponent(target || ""), undefined, true);
      var status = ctx.el(
        "p",
        data.verify.ok ? "audit-ok" : "audit-bad",
        data.verify.ok
          ? ctx.labelText("Chain intact", "ಸರಪಳಿ ಸರಿಯಾಗಿದೆ") + " · " + data.verify.count + " · " + shortHash(data.latest_hash)
          : ctx.labelText("Admin audit tampered at #", "ಆಡಿಟ್ ಬದಲಾಗಿದೆ #") + data.verify.first_bad_index
      );
      box.appendChild(status);
      if (!data.entries.length) {
        box.appendChild(note(ctx, ctx.labelText("No admin changes yet.", "ಇನ್ನೂ ಯಾವುದೇ ಬದಲಾವಣೆ ಇಲ್ಲ.")));
        return;
      }
      var list = ctx.el("div", "audit-list");
      data.entries.forEach(function (e) {
        var row = ctx.el("div", "audit-row" + (e.highlight ? " audit-highlight" : ""));
        row.appendChild(ctx.el("div", "audit-top", "#" + e.idx + " · " + e.action + " · " + e.target));
        row.appendChild(ctx.el("div", "muted", ctx.formatDateTime(e.at) + " · " + e.actor + " · “" + e.reason + "”"));
        list.appendChild(row);
      });
      box.appendChild(list);
    } catch (err) {
      if (err.message !== "PIN_REQUIRED" && err.message !== "UNAUTHORIZED") {
        box.appendChild(ctx.el("p", "muted", err.message));
      }
    }
  }

  // Reason input shared by every admin write form.
  function reasonField(ctx) {
    var wrap = ctx.el("div", "control-group");
    var label = ctx.el("label", "control-label", ctx.labelText("Reason (required, 5+ characters)", "ಕಾರಣ (ಕಡ್ಡಾಯ)"));
    var input = ctx.el("input", "text-input");
    input.type = "text";
    input.maxLength = 500;
    input.placeholder = ctx.labelText("Why are you making this change?", "ಈ ಬದಲಾವಣೆ ಏಕೆ?");
    wrap.appendChild(label);
    wrap.appendChild(input);
    return { node: wrap, input: input };
  }

  function adminOnlyNote(ctx) {
    return note(
      ctx,
      ctx.labelText(
        "Changing this needs Admin mode (Settings → Admin).",
        "ಇದನ್ನು ಬದಲಿಸಲು ಅಡ್ಮಿನ್ ಮೋಡ್ ಬೇಕು (ಸೆಟ್ಟಿಂಗ್ಸ್ → ಅಡ್ಮಿನ್)."
      )
    );
  }

  window.DWARAPALA_SECTION_HELPERS = {
    errorBox: errorBox,
    note: note,
    shortHash: shortHash,
    renderAuditList: renderAuditList,
    reasonField: reasonField,
    adminOnlyNote: adminOnlyNote
  };

  // ---------- Settings → Admin ----------

  function renderAdmin(panel, ctx) {
    var box = ctx.el("div", "control-panel form-panel");
    panel.appendChild(box);
    box.appendChild(ctx.el("h3", "", ctx.labelText("Admin mode", "ಅಡ್ಮಿನ್ ಮೋಡ್")));
    box.appendChild(
      note(
        ctx,
        ctx.labelText(
          "Admin mode unlocks write actions only: risk thresholds, trusted lists, cases, labels and admin reset. It can never authorize a payment or turn off a gateway check. Every change needs a reason and is recorded in the admin audit.",
          "ಅಡ್ಮಿನ್ ಮೋಡ್ ಬದಲಾವಣೆಗಳನ್ನು ಮಾತ್ರ ತೆರೆಯುತ್ತದೆ. ಇದು ಯಾವುದೇ ಪಾವತಿಯನ್ನು ಅನುಮತಿಸುವುದಿಲ್ಲ ಅಥವಾ ಪರಿಶೀಲನೆಯನ್ನು ನಿಲ್ಲಿಸುವುದಿಲ್ಲ."
        )
      )
    );
    var out = ctx.el("div", "result-slot");

    if (ctx.isAdmin()) {
      var on = ctx.el("p", "audit-ok", ctx.labelText("Admin mode is ON for this browser tab.", "ಈ ಟ್ಯಾಬ್‌ನಲ್ಲಿ ಅಡ್ಮಿನ್ ಮೋಡ್ ಆನ್ ಆಗಿದೆ."));
      box.appendChild(on);
      var lockBtn = ctx.el("button", "pill pill-muted", ctx.labelText("Lock admin mode", "ಅಡ್ಮಿನ್ ಮೋಡ್ ಲಾಕ್ ಮಾಡಿ"));
      lockBtn.type = "button";
      lockBtn.addEventListener("click", function () {
        ctx.setAdminToken("");
        ctx.refresh("settings");
      });
      box.appendChild(lockBtn);
      ctx.adminCall("POST", "/admin/session").catch(function (err) {
        on.className = "audit-bad";
        on.textContent = err.message;
      });
      var extra = (window.DWARAPALA_ADMIN_EXTRAS || []);
      extra.forEach(function (fn) {
        fn(box, ctx);
      });
    } else {
      var form = ctx.el("form", "admin-form");
      var input = ctx.el("input", "text-input");
      input.type = "password";
      input.autocomplete = "off";
      input.placeholder = ctx.labelText("Admin token", "ಅಡ್ಮಿನ್ ಟೋಕನ್");
      input.setAttribute("aria-label", "Admin token");
      var btn = ctx.el("button", "pill pill-gold", ctx.labelText("Unlock", "ತೆರೆಯಿರಿ"));
      btn.type = "submit";
      form.appendChild(input);
      form.appendChild(btn);
      form.addEventListener("submit", async function (e) {
        e.preventDefault();
        var val = input.value.trim();
        input.value = "";
        if (!val) {
          return;
        }
        ctx.setAdminToken(val);
        try {
          await ctx.adminCall("POST", "/admin/session");
          ctx.refresh("settings");
        } catch (err) {
          ctx.setAdminToken("");
          ctx.clearNode(out);
          out.appendChild(ctx.el("div", "result-card", err.message));
        }
      });
      box.appendChild(form);
      box.appendChild(
        note(ctx, ctx.labelText(
          "The token is kept only in this tab (sessionStorage) and sent only to /admin routes.",
          "ಟೋಕನ್ ಈ ಟ್ಯಾಬ್‌ನಲ್ಲಿ ಮಾತ್ರ ಇರುತ್ತದೆ."
        ))
      );
    }
    panel.appendChild(out);
    renderAuditList(ctx, panel, "", ctx.labelText("Recent admin changes", "ಇತ್ತೀಚಿನ ಅಡ್ಮಿನ್ ಬದಲಾವಣೆಗಳು"));
  }

  S.settings = [{ id: "admin", en: "Admin", kn: "ಅಡ್ಮಿನ್", render: renderAdmin }];

  window.DWARAPALA_SECTIONS = S;
})();
