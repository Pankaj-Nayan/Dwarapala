(function () {
  "use strict";
  async function history(panel, ctx) {
    try {
      var data = await ctx.apiCall("GET", "/demo/qr/history", undefined, true);
      panel.appendChild(ctx.el("p", "section-note", "Recent QR checks · " + data.count + " retained (up to 500)"));
      panel.appendChild(ctx.el("h3", "", "Most common scam types"));
      Object.entries(data.scam_types).forEach(function (entry) {
        panel.appendChild(ctx.el("p", "finding-row", entry[0] + " · " + entry[1]));
      });
      if (!data.entries.length) panel.appendChild(ctx.el("p", "muted", "Check a QR payload to begin its history."));
      data.entries.forEach(function (entry) {
        var card = ctx.el("div", "result-card");
        card.appendChild(ctx.el("p", "", entry.at + " · " + entry.level + " · " + (entry.payee || "Unrecognized payee")));
        (entry.fields.fields || []).forEach(function (field) {
          card.appendChild(ctx.el("p", "finding-row", field.label + " · " + field.value));
        });
        panel.appendChild(card);
      });
    } catch (error) {
      panel.appendChild(ctx.el("p", "finding-row", error.message));
    }
  }
  window.DWARAPALA_SECTIONS.check = [{id: "history", en: "QR history", kn: "QR history", render: history}];
})();
