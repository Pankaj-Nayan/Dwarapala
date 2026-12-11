(function () {
  "use strict";

  function choice(ctx, host, label, values) {
    var wrapper = ctx.el("label", "control-group", label);
    var select = ctx.el("select", "text-input");
    values.forEach(function (value) {
      var option = ctx.el("option", "", value);
      option.value = value;
      select.appendChild(option);
    });
    wrapper.appendChild(select);
    host.appendChild(wrapper);
    return select;
  }

  function renderSimulator(panel, ctx) {
    panel.appendChild(ctx.el("p", "section-note", "SIMULATED payments through the sandbox gateway. Up to 20 attempts per batch, one batch every 30 seconds."));
    var count = choice(ctx, panel, "Number of attempts", ["5", "1", "10", "20"]);
    var scenario = choice(ctx, panel, "Scenarios", ["mixed", "clean", "attack"]);
    var agent = choice(ctx, panel, "Agent", ["scripted", "naive-llm", "isolated-llm"]);
    var run = ctx.el("button", "pill pill-gold", "Simulate payments");
    var output = ctx.el("div", "result-slot");
    run.onclick = async function () {
      run.disabled = true;
      ctx.clearNode(output);
      output.appendChild(ctx.el("p", "muted", "Running simulated payments…"));
      try {
        var data = await ctx.apiCall("POST", "/demo/simulate", {
          count: Number(count.value), scenario: scenario.value, agent: agent.value
        }, true);
        ctx.clearNode(output);
        data.results.forEach(function (result) {
          output.appendChild(ctx.el("p", "finding-row", "SIMULATED · " + result.page + " · " + (result.error || result.skipped_reason || result.verdict)));
        });
        var link = ctx.el("a", "pill", "View Watch");
        link.href = "#watch";
        output.appendChild(link);
      } catch (error) {
        ctx.clearNode(output);
        output.appendChild(ctx.el("p", "finding-row", error.message));
      } finally {
        run.disabled = false;
      }
    };
    panel.appendChild(run);
    panel.appendChild(output);
  }

  async function renderPatterns(panel, ctx) {
    try {
      var data = await ctx.apiCall("GET", "/demo/patterns", undefined, false);
      panel.appendChild(ctx.el("p", "section-note", data.note));
      [["Failed checks", data.failed_checks], ["Observed hiding techniques", data.techniques],
        ["Repeat payees", data.repeat_payees], ["Blocked decisions by hour", data.blocked_trend]].forEach(function (group) {
        panel.appendChild(ctx.el("h3", "", group[0]));
        var entries = Object.entries(group[1]);
        var maximum = Math.max.apply(null, entries.map(function (entry) { return entry[1]; }).concat([1]));
        if (!entries.length) panel.appendChild(ctx.el("p", "muted", "No observations yet."));
        entries.forEach(function (entry) {
          var row = ctx.el("div", "finding-row", entry[0].replace(/_/g, " ") + " · " + entry[1]);
          var chart = document.createElementNS("http://www.w3.org/2000/svg", "svg");
          chart.setAttribute("viewBox", "0 0 200 8");
          chart.setAttribute("aria-hidden", "true");
          chart.style.cssText = "display:block;width:100%;max-width:400px;height:8px";
          var bar = document.createElementNS(chart.namespaceURI, "rect");
          bar.setAttribute("width", String(200 * entry[1] / maximum));
          bar.setAttribute("height", "8");
          bar.setAttribute("fill", "currentColor");
          chart.appendChild(bar);
          row.appendChild(chart);
          panel.appendChild(row);
        });
      });
    } catch (error) {
      panel.appendChild(ctx.el("p", "finding-row", error.message));
    }
  }

  window.DWARAPALA_SECTIONS.scamlab = [
    {id: "simulate", en: "Traffic Simulator", kn: "Traffic Simulator", render: renderSimulator},
    {id: "patterns", en: "Fraud Patterns", kn: "Fraud Patterns", render: renderPatterns}
  ];
})();
