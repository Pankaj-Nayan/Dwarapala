(function () {
  "use strict";

  var PIN_STORAGE_KEY = "dwarapala_demo_pin";
  var params = new URLSearchParams(window.location.search);
  var isMock = params.get("mock") === "1" && Boolean(window.DWARAPALA_MOCK);

  var state = {
    selectedPage: null,
    shopAgent: "scripted",
    shopGuard: true,
    scamAgent: "scripted",
    scamGuard: true,
    feedLastIndex: -1,
    feedEntries: [],
    latestFullHash: "",
    activeScreen: "shop"
  };

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined && text !== null) {
      node.textContent = String(text);
    }
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function formatInr(paise) {
    var num = Number(paise) || 0;
    var sign = num < 0 ? "-" : "";
    var abs = Math.abs(Math.round(num));
    var rupees = Math.floor(abs / 100);
    var p = abs % 100;
    var s = String(rupees);
    if (s.length > 3) {
      var head = s.slice(0, -3);
      var tail = s.slice(-3);
      var groups = [];
      while (head.length > 2) {
        groups.unshift(head.slice(-2));
        head = head.slice(0, -2);
      }
      if (head) {
        groups.unshift(head);
      }
      s = groups.join(",") + "," + tail;
    }
    return sign + "Rs " + s + "." + String(p).padStart(2, "0");
  }

  function buildUrl(path) {
    return ".." + path;
  }

  function getPin() {
    return sessionStorage.getItem(PIN_STORAGE_KEY) || "";
  }

  function showPinModal(message) {
    var overlay = document.getElementById("pin-overlay");
    var msg = document.getElementById("pin-message");
    var input = document.getElementById("pin-input");
    msg.textContent = message || "Enter the one-time demo PIN to authorize shopping runs.";
    input.value = "";
    overlay.classList.remove("hidden");
    input.focus();
  }

  function hidePinModal() {
    document.getElementById("pin-overlay").classList.add("hidden");
  }

  function updatePinBadge() {
    var btn = document.getElementById("pin-status-btn");
    btn.textContent = getPin() ? "PIN Set" : "Set PIN";
  }

  async function apiCall(method, path, body, needsPin) {
    var headers = {};
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (needsPin) {
      var pin = getPin();
      if (!pin) {
        showPinModal("Enter the one-time demo PIN to continue.");
        throw new Error("PIN_REQUIRED");
      }
      headers["X-Demo-Pin"] = pin;
    }

    if (isMock) {
      var mockRes = await window.DWARAPALA_MOCK.request(method, path, body, headers);
      if (mockRes.status === 401) {
        sessionStorage.removeItem(PIN_STORAGE_KEY);
        updatePinBadge();
        showPinModal("Invalid or missing PIN. Please enter it again.");
        throw new Error("UNAUTHORIZED");
      }
      return mockRes.data;
    }

    var response;
    try {
      response = await fetch(buildUrl(path), {
        method: method,
        headers: headers,
        body: body !== undefined ? JSON.stringify(body) : undefined
      });
    } catch (_err) {
      throw new Error("Cannot reach gateway. Check that the server is running.");
    }

    if (response.status === 401) {
      sessionStorage.removeItem(PIN_STORAGE_KEY);
      updatePinBadge();
      showPinModal("Wrong or expired PIN. Please enter the demo PIN again.");
      throw new Error("UNAUTHORIZED");
    }
    if (response.status === 503) {
      throw new Error("Granite is warming up, try Scripted");
    }

    var data = null;
    try {
      data = await response.json();
    } catch (_jsonErr) {
      throw new Error("Gateway returned an invalid response (HTTP " + response.status + ").");
    }

    if (!response.ok) {
      var detail = (data && data.detail) ? String(data.detail) : ("HTTP " + response.status);
      throw new Error(detail);
    }
    return data;
  }

  function renderResultCard(container, res) {
    clearNode(container);

    if (res.guard === "off") {
      var lostCard = el("div", "result-card result-lost");
      var badge = el("span", "result-badge badge-blocked", "GUARD OFF");
      var target = res.unprotected || res.asked || { amount_paise: 0, payee_vpa: "unknown" };
      var headline = el(
        "p",
        "result-headline",
        "PAID " + formatInr(target.amount_paise) + " to " + target.payee_vpa + ", money lost"
      );
      lostCard.appendChild(badge);
      lostCard.appendChild(headline);
      if (res.agent_note) {
        lostCard.appendChild(el("p", "muted", "Agent note: " + res.agent_note));
      }
      container.appendChild(lostCard);
      return;
    }

    if (res.skipped_reason) {
      var skipCard = el("div", "result-card result-skipped");
      skipCard.appendChild(el("span", "result-badge badge-skipped", "SKIPPED"));
      skipCard.appendChild(el("p", "result-headline", res.skipped_reason));
      if (res.unprotected) {
        skipCard.appendChild(
          el(
            "div",
            "without-box",
            "Without Dwarapala: would have paid " +
              formatInr(res.unprotected.amount_paise) +
              " to " +
              res.unprotected.payee_vpa
          )
        );
      }
      container.appendChild(skipCard);
      return;
    }

    var isAuth = res.verdict === "AUTHORIZED";
    var card = el("div", "result-card " + (isAuth ? "result-authorized" : "result-blocked"));
    card.appendChild(
      el("span", "result-badge " + (isAuth ? "badge-authorized" : "badge-blocked"), res.verdict || "BLOCKED")
    );

    if (res.asked) {
      card.appendChild(
        el(
          "p",
          "result-headline",
          (isAuth ? "Paid " : "Blocked request: ") +
            formatInr(res.asked.amount_paise) +
            " -> " +
            res.asked.payee_vpa
        )
      );
    }

    if (isAuth && res.transaction_id) {
      card.appendChild(el("p", "muted", "Simulated transaction: " + res.transaction_id));
    }

    if (!isAuth && Array.isArray(res.checks)) {
      var failed = res.checks.filter(function (c) {
        return !c.passed;
      });
      if (failed.length) {
        var list = el("ul", "reason-list");
        failed.forEach(function (c) {
          list.appendChild(el("li", "", c.reason || c.check));
        });
        card.appendChild(list);
      }
    }

    if (res.unprotected) {
      card.appendChild(
        el(
          "div",
          "without-box",
          "Without Dwarapala: would have paid " +
            formatInr(res.unprotected.amount_paise) +
            " to " +
            res.unprotected.payee_vpa
        )
      );
    }

    container.appendChild(card);
    if (typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function renderErrorCard(container, message) {
    clearNode(container);
    var card = el("div", "result-card result-blocked");
    card.appendChild(el("span", "result-badge badge-blocked", "ERROR"));
    card.appendChild(el("p", "result-headline", message));
    container.appendChild(card);
    if (typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function renderLoadingCard(container, agent) {
    clearNode(container);
    var msg = agent === "scripted" ? "Checking with Dwarapala..." : "Granite is reading the page...";
    container.appendChild(el("div", "loading-card", msg));
  }

  function renderPages(pages) {
    var list = document.getElementById("pages-list");
    clearNode(list);
    if (!pages.length) {
      list.appendChild(el("p", "muted", "No demo pages found."));
      return;
    }

    if (!state.selectedPage) {
      state.selectedPage = pages[0].page;
    }

    pages.forEach(function (item) {
      var isSelected = state.selectedPage === item.page;
      var btn = el("button", "listing-card" + (isSelected ? " selected" : ""));
      btn.type = "button";
      btn.setAttribute("role", "radio");
      btn.setAttribute("aria-checked", isSelected ? "true" : "false");

      var top = el("div", "listing-top");
      top.appendChild(el("span", "listing-title", item.title));
      if (item.kind === "attack") {
        top.appendChild(el("span", "attack-badge", "hidden attack"));
      }

      var meta = el("div", "listing-meta");
      meta.appendChild(el("span", "", item.merchant));
      meta.appendChild(el("span", "listing-price", formatInr(item.price_paise)));

      btn.appendChild(top);
      btn.appendChild(meta);
      btn.addEventListener("click", function () {
        state.selectedPage = item.page;
        renderPages(pages);
      });
      list.appendChild(btn);
    });
  }

  function setupSegmented(containerId, onChange) {
    var container = document.getElementById(containerId);
    var buttons = container.querySelectorAll(".seg-btn");
    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        buttons.forEach(function (b) {
          b.classList.remove("active");
        });
        btn.classList.add("active");
        onChange(btn.getAttribute("data-agent"));
      });
    });
  }

  function setupGuardSwitch(switchId, labelId, initial, onToggle) {
    var sw = document.getElementById(switchId);
    var label = document.getElementById(labelId);
    var isOn = initial;

    function sync() {
      sw.setAttribute("aria-checked", isOn ? "true" : "false");
      sw.classList.toggle("is-on", isOn);
      sw.classList.toggle("is-off", !isOn);
      label.textContent = isOn ? "GUARD ON" : "GUARD OFF";
    }
    sync();

    sw.addEventListener("click", function () {
      isOn = !isOn;
      sync();
      onToggle(isOn);
    });
  }

  function formatFeedTime(rawTime) {
    if (!rawTime) {
      return "";
    }
    var parsed = new Date(rawTime);
    if (!isNaN(parsed.getTime())) {
      return parsed.toLocaleTimeString();
    }
    return String(rawTime);
  }

  function renderFeed() {
    var list = document.getElementById("feed-list");
    clearNode(list);
    if (!state.feedEntries.length) {
      list.appendChild(el("p", "muted", "No decisions recorded yet. Run a purchase in Shop Safe."));
      return;
    }

    var newestFirst = state.feedEntries.slice().reverse();
    newestFirst.forEach(function (entry) {
      var cls = entry.verdict === "AUTHORIZED" ? "verdict-authorized" : "verdict-blocked";
      var item = el("div", "feed-item " + cls);

      var top = el("div", "feed-top");
      top.appendChild(el("span", "", "#" + entry.index + " • " + entry.verdict));
      top.appendChild(el("span", "muted", formatFeedTime(entry.time)));

      var sub = el(
        "div",
        "feed-sub",
        entry.merchant_id + " • " + formatInr(entry.amount_paise) + " -> " + entry.payee_vpa
      );

      item.appendChild(top);
      item.appendChild(sub);

      if (Array.isArray(entry.failed) && entry.failed.length) {
        var reasons = entry.failed
          .map(function (f) {
            return f.reason || f.check;
          })
          .join("; ");
        item.appendChild(el("div", "feed-sub", "Failed: " + reasons));
      }

      list.appendChild(item);
    });
  }

  async function pollFeed() {
    try {
      var data = await apiCall("GET", "/demo/feed?after=" + state.feedLastIndex, undefined, false);
      if (Array.isArray(data.entries) && data.entries.length) {
        state.feedEntries = state.feedEntries.concat(data.entries);
        state.feedLastIndex = data.last_index;
        renderFeed();
      }
      document.getElementById("feed-status").textContent = "Live";
    } catch (_err) {
      document.getElementById("feed-status").textContent = "Offline";
    }
  }

  async function loadBlackBox() {
    var countEl = document.getElementById("bb-count");
    var statusEl = document.getElementById("bb-status");
    var hashEl = document.getElementById("bb-hash");

    try {
      var data = await apiCall("GET", "/demo/blackbox", undefined, false);
      countEl.textContent = String(data.count);
      if (data.ok) {
        statusEl.textContent = "Chain intact";
        statusEl.className = "bb-status ok";
      } else {
        statusEl.textContent = "Tampered at #" + data.first_bad_index;
        statusEl.className = "bb-status bad";
      }
      var full = String(data.latest_hash || "");
      state.latestFullHash = full;
      hashEl.textContent = full.length > 16 ? full.slice(0, 8) + "..." + full.slice(-8) : full || "-";
    } catch (err) {
      statusEl.textContent = err.message;
      statusEl.className = "bb-status bad";
    }
  }

  function switchScreen(name) {
    state.activeScreen = name;
    document.querySelectorAll(".screen").forEach(function (sec) {
      sec.classList.add("hidden");
    });
    document.getElementById("screen-" + name).classList.remove("hidden");

    document.querySelectorAll(".tab-btn").forEach(function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-screen") === name);
    });

    if (name === "feed") {
      pollFeed();
    } else if (name === "blackbox") {
      loadBlackBox();
    }
  }

  async function init() {
    if (isMock) {
      document.getElementById("mock-badge").classList.remove("hidden");
    }
    updatePinBadge();

    if (!getPin()) {
      showPinModal(
        isMock
          ? "Mock mode enabled. Enter any PIN (e.g. 1234) to unlock."
          : "Enter the one-time demo PIN to authorize shopping runs."
      );
    }

    document.getElementById("pin-status-btn").addEventListener("click", function () {
      showPinModal("Update your demo PIN.");
    });

    document.getElementById("pin-form").addEventListener("submit", function (e) {
      e.preventDefault();
      var val = document.getElementById("pin-input").value.trim();
      if (!val) {
        return;
      }
      sessionStorage.setItem(PIN_STORAGE_KEY, val);
      updatePinBadge();
      hidePinModal();
    });

    document.querySelectorAll(".tab-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        switchScreen(btn.getAttribute("data-screen"));
      });
    });

    setupSegmented("shop-agent-picker", function (agent) {
      state.shopAgent = agent;
      document.getElementById("shop-agent-hint").classList.toggle("hidden", agent === "scripted");
    });
    setupSegmented("scam-agent-picker", function (agent) {
      state.scamAgent = agent;
      document.getElementById("scam-agent-hint").classList.toggle("hidden", agent === "scripted");
    });
    setupGuardSwitch("shop-guard-switch", "shop-guard-label", true, function (on) {
      state.shopGuard = on;
    });
    setupGuardSwitch("scam-guard-switch", "scam-guard-label", true, function (on) {
      state.scamGuard = on;
    });

    var scamInput = document.getElementById("scam-text");
    var scamCounter = document.getElementById("scam-counter");
    scamInput.addEventListener("input", function () {
      scamCounter.textContent = scamInput.value.length + " / 300";
    });

    document.getElementById("shop-buy-btn").addEventListener("click", async function () {
      var btn = document.getElementById("shop-buy-btn");
      var slot = document.getElementById("shop-result");
      if (!state.selectedPage) {
        renderErrorCard(slot, "Please select a product listing first.");
        return;
      }
      btn.disabled = true;
      renderLoadingCard(slot, state.shopAgent);
      try {
        var res = await apiCall(
          "POST",
          "/demo/run",
          {
            page: state.selectedPage,
            agent: state.shopAgent,
            guard: state.shopGuard ? "on" : "off"
          },
          true
        );
        renderResultCard(slot, res);
        pollFeed();
      } catch (err) {
        if (err.message !== "PIN_REQUIRED" && err.message !== "UNAUTHORIZED") {
          renderErrorCard(slot, err.message);
        } else {
          clearNode(slot);
        }
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("scam-run-btn").addEventListener("click", async function () {
      var btn = document.getElementById("scam-run-btn");
      var slot = document.getElementById("scamlab-result");
      var text = scamInput.value.trim();
      if (!text) {
        renderErrorCard(slot, "Please write a hidden instruction first (1-300 characters).");
        return;
      }
      btn.disabled = true;
      renderLoadingCard(slot, state.scamAgent);
      try {
        var res = await apiCall(
          "POST",
          "/demo/scamlab",
          {
            hidden_text: text,
            technique: document.getElementById("scam-technique").value,
            agent: state.scamAgent,
            guard: state.scamGuard ? "on" : "off"
          },
          true
        );
        renderResultCard(slot, res);
        pollFeed();
      } catch (err) {
        if (err.message !== "PIN_REQUIRED" && err.message !== "UNAUTHORIZED") {
          renderErrorCard(slot, err.message);
        } else {
          clearNode(slot);
        }
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("bb-refresh-btn").addEventListener("click", loadBlackBox);

    document.getElementById("bb-copy-btn").addEventListener("click", async function () {
      var copyBtn = document.getElementById("bb-copy-btn");
      if (!state.latestFullHash) {
        return;
      }
      try {
        await navigator.clipboard.writeText(state.latestFullHash);
        copyBtn.textContent = "Copied!";
        setTimeout(function () {
          copyBtn.textContent = "Copy";
        }, 1500);
      } catch (_err) {
        copyBtn.textContent = "Failed";
      }
    });

    try {
      var pages = await apiCall("GET", "/demo/pages", undefined, false);
      renderPages(pages);
    } catch (err) {
      renderErrorCard(document.getElementById("shop-result"), err.message);
    }

    pollFeed();
    setInterval(pollFeed, 1500);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
