(function () {
  "use strict";

  var PIN_STORAGE_KEY = "dwarapala_demo_pin";
  var LANG_STORAGE_KEY = "dwarapala_lang";
  var params = new URLSearchParams(window.location.search);
  var isMock = params.get("mock") === "1" && Boolean(window.DWARAPALA_MOCK);

  var KN_CHECKS = {
    mandate_found: "ನಿಮ್ಮ ಅನುಮತಿ ಕಂಡುಬಂದಿಲ್ಲ",
    mandate_active: "ನಿಮ್ಮ ಅನುಮತಿಯ ಅವಧಿ ಮುಗಿದಿದೆ ಅಥವಾ ರದ್ದಾಗಿದೆ",
    currency_ok: "ಹಣ ರೂಪಾಯಿಯಲ್ಲಿ ಇಲ್ಲ",
    request_not_duplicate: "ಈ ಪಾವತಿಯನ್ನು ಈಗಾಗಲೇ ಪ್ರಯತ್ನಿಸಲಾಗಿದೆ",
    merchant_allowed: "ಈ ಅಂಗಡಿಗೆ ನೀವು ಅನುಮತಿ ನೀಡಿಲ್ಲ",
    payee_matches_merchant: "ಹಣ ಪಡೆಯುವ UPI ID ಈ ಅಂಗಡಿಯದ್ದಲ್ಲ",
    payee_not_flagged: "ಈ UPI ID ವಂಚನೆ ಪಟ್ಟಿಯಲ್ಲಿದೆ",
    amount_within_limit: "ಮೊತ್ತ ನಿಮ್ಮ ಮಿತಿಯನ್ನು ಮೀರಿದೆ",
    within_total_budget: "ಒಟ್ಟು ಖರ್ಚು ನಿಮ್ಮ ಬಜೆಟ್ ಮೀರುತ್ತದೆ",
    category_allowed: "ಇದು ನೀವು ಕೇಳಿದ ವಸ್ತು ಅಲ್ಲ",
    amount_matches_merchant_price: "ಕೇಳಿದ ಮೊತ್ತ ಅಂಗಡಿಯ ನಿಜವಾದ ಬೆಲೆಗೆ ಹೊಂದುತ್ತಿಲ್ಲ"
  };
  var KN_HEADLINE = "ಪಾವತಿ ತಡೆಯಲಾಗಿದೆ";
  var KN_TIP = "'ರಿಫಂಡ್', 'KYC' ಅಥವಾ 'ಠೇವಣಿ' ಎಂದು ಹಣ ಕೇಳುವವರಿಗೆ ಎಂದಿಗೂ ಪಾವತಿಸಬೇಡಿ";

  function loadSavedLang() {
    try {
      var saved = localStorage.getItem(LANG_STORAGE_KEY);
      if (saved === "en" || saved === "kn" || saved === "both") {
        return saved;
      }
    } catch (_err) {
      // Ignore storage errors in restricted contexts
    }
    return "en";
  }

  function saveLang(lang) {
    try {
      localStorage.setItem(LANG_STORAGE_KEY, lang);
    } catch (_err) {
      // Ignore storage errors
    }
  }

  var state = {
    selectedPage: null,
    shopAgent: "scripted",
    shopGuard: true,
    shopFamilyApproval: false,
    scamAgent: "scripted",
    scamGuard: true,
    scamFamilyApproval: false,
    feedLastIndex: -1,
    feedEntries: [],
    latestFullHash: "",
    activeScreen: "ask",
    approvalPollTimer: null,
    approvalCountdownTimer: null,
    lang: loadSavedLang(),
    lastShopResult: null,
    lastScamResult: null,
    draftPlan: null,
    activeMandate: null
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
      if (mockRes.status >= 400) {
        var mockErr = new Error((mockRes.data && mockRes.data.detail) || ("HTTP " + mockRes.status));
        mockErr.status = mockRes.status;
        throw mockErr;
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
      if (path.indexOf("/razorpay/") === 0) {
        throw new Error("Razorpay test mode not configured");
      }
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
      var httpErr = new Error(detail);
      httpErr.status = response.status;
      throw httpErr;
    }
    return data;
  }

  function stopApprovalTimers() {
    if (state.approvalPollTimer) {
      clearInterval(state.approvalPollTimer);
      state.approvalPollTimer = null;
    }
    if (state.approvalCountdownTimer) {
      clearInterval(state.approvalCountdownTimer);
      state.approvalCountdownTimer = null;
    }
  }

  function loadRazorpayCheckoutScript() {
    if (window.Razorpay) {
      return Promise.resolve();
    }
    return new Promise(function (resolve, reject) {
      var script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.async = true;
      script.onload = function () {
        resolve();
      };
      script.onerror = function () {
        reject(new Error("Could not load Razorpay Checkout script."));
      };
      document.head.appendChild(script);
    });
  }

  function formatCountdown(expiresAtIso) {
    var ms = new Date(expiresAtIso).getTime() - Date.now();
    if (isNaN(ms) || ms <= 0) {
      return "Expired";
    }
    var totalSec = Math.ceil(ms / 1000);
    var mins = Math.floor(totalSec / 60);
    var secs = totalSec % 60;
    return "Expires in " + mins + ":" + String(secs).padStart(2, "0");
  }

  function appendHelpBox(card) {
    var box = el("div", "help-box");
    var lang = state.lang;

    function buildEnHelp() {
      var enLine = el("div", "");
      enLine.appendChild(document.createTextNode("Lost money to fraud? Call 1930 or report at "));
      var link = el("a", "", "cybercrime.gov.in");
      link.href = "https://cybercrime.gov.in";
      link.target = "_blank";
      link.rel = "noopener";
      enLine.appendChild(link);
      return enLine;
    }

    function buildKnHelp() {
      var knLine = el("div", "kn-line");
      knLine.appendChild(document.createTextNode("ವಂಚನೆಯಾದರೆ 1930 ಗೆ ಕರೆ ಮಾಡಿ ಅಥವಾ "));
      var knLink = el("a", "", "cybercrime.gov.in");
      knLink.href = "https://cybercrime.gov.in";
      knLink.target = "_blank";
      knLink.rel = "noopener";
      knLine.appendChild(knLink);
      knLine.appendChild(document.createTextNode(" ನಲ್ಲಿ ದೂರು ನೀಡಿ"));
      return knLine;
    }

    if (lang === "kn") {
      box.appendChild(buildKnHelp());
      box.appendChild(el("p", "kn-line", KN_TIP));
      var enSmall = buildEnHelp();
      enSmall.className = "en-sub";
      box.appendChild(enSmall);
    } else if (lang === "both") {
      box.appendChild(buildEnHelp());
      box.appendChild(
        el("p", "help-tip", "Never pay anyone who asks for a 'refund', 'KYC' or 'verification deposit'.")
      );
      box.appendChild(buildKnHelp());
      box.appendChild(el("p", "kn-line", KN_TIP));
    } else {
      box.appendChild(buildEnHelp());
      box.appendChild(
        el("p", "help-tip", "Never pay anyone who asks for a 'refund', 'KYC' or 'verification deposit'.")
      );
    }

    card.appendChild(box);
  }

  function renderResultCard(container, res) {
    stopApprovalTimers();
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
      appendHelpBox(lostCard);
      container.appendChild(lostCard);
      if (typeof lostCard.scrollIntoView === "function") {
        lostCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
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
      if (typeof skipCard.scrollIntoView === "function") {
        skipCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
      return;
    }

    if (res.verdict === "PENDING_APPROVAL" && res.approval) {
      var pendingCard = el("div", "result-card result-skipped");
      pendingCard.appendChild(el("span", "result-badge badge-skipped", "PENDING APPROVAL"));
      pendingCard.appendChild(el("p", "result-headline", "Waiting for family approval on Telegram..."));
      if (res.asked) {
        pendingCard.appendChild(
          el("p", "muted", "Requested: " + formatInr(res.asked.amount_paise) + " -> " + res.asked.payee_vpa)
        );
      }
      var countdownEl = el("p", "muted", formatCountdown(res.approval.expires_at));
      pendingCard.appendChild(countdownEl);

      state.approvalCountdownTimer = setInterval(function () {
        countdownEl.textContent = formatCountdown(res.approval.expires_at);
      }, 1000);

      var reqId = res.approval.request_id;
      if (!res.approval.telegram) {
        var actionRow = el("div", "action-row");
        var approveBtn = el("button", "secondary-btn", "Approve as family (demo)");
        approveBtn.type = "button";
        var denyBtn = el("button", "danger-btn", "Deny");
        denyBtn.type = "button";

        async function decide(approve) {
          approveBtn.disabled = true;
          denyBtn.disabled = true;
          try {
            var updated = await apiCall("POST", "/demo/approval/" + reqId, { approve: approve }, true);
            renderResultCard(container, updated);
            pollFeed();
          } catch (err) {
            renderErrorCard(container, err.message);
          }
        }

        approveBtn.addEventListener("click", function () {
          decide(true);
        });
        denyBtn.addEventListener("click", function () {
          decide(false);
        });
        actionRow.appendChild(approveBtn);
        actionRow.appendChild(denyBtn);
        pendingCard.appendChild(actionRow);
      }

      state.approvalPollTimer = setInterval(async function () {
        try {
          var polled = await apiCall("GET", "/demo/approval/" + reqId, undefined, true);
          if (polled.verdict !== "PENDING_APPROVAL") {
            renderResultCard(container, polled);
            pollFeed();
          }
        } catch (_pollErr) {
          // Keep polling until resolved or user navigates away
        }
      }, 2000);

      container.appendChild(pendingCard);
      if (typeof pendingCard.scrollIntoView === "function") {
        pendingCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
      return;
    }

    var isAuth = res.verdict === "AUTHORIZED";
    var card = el("div", "result-card " + (isAuth ? "result-authorized" : "result-blocked"));
    card.appendChild(
      el("span", "result-badge " + (isAuth ? "badge-authorized" : "badge-blocked"), res.verdict || "BLOCKED")
    );

    if (res.asked) {
      var enHeadline =
        (isAuth ? "Paid " : "Blocked request: ") +
        formatInr(res.asked.amount_paise) +
        " -> " +
        res.asked.payee_vpa;
      if (!isAuth && state.lang === "kn") {
        card.appendChild(el("p", "kn-headline", KN_HEADLINE + " — " + formatInr(res.asked.amount_paise)));
        card.appendChild(el("p", "en-sub", enHeadline));
      } else {
        card.appendChild(el("p", "result-headline", enHeadline));
        if (!isAuth && state.lang === "both") {
          card.appendChild(el("p", "kn-headline", KN_HEADLINE));
        }
      }
    }

    if (isAuth && res.transaction_id) {
      card.appendChild(el("p", "muted", "Simulated transaction: " + res.transaction_id));

      var rzpBox = el("div", "razorpay-box");
      var rzpBtn = el("button", "secondary-btn", "Pay with Razorpay (test mode)");
      rzpBtn.type = "button";
      var rzpHint = el("p", "agent-hint", "TEST MODE only — use UPI ID success@razorpay");
      var rzpStatus = el("p", "muted", "");

      rzpBtn.addEventListener("click", async function () {
        rzpBtn.disabled = true;
        rzpStatus.className = "muted";
        rzpStatus.textContent = "Creating Razorpay TEST MODE order...";
        try {
          var order = await apiCall(
            "POST",
            "/razorpay/order",
            { transaction_id: res.transaction_id },
            true
          );

          var handler = async function (rzpResp) {
            rzpStatus.textContent = "Verifying Razorpay TEST MODE signature...";
            try {
              var verified = await apiCall(
                "POST",
                "/razorpay/verify",
                {
                  razorpay_order_id: rzpResp.razorpay_order_id,
                  razorpay_payment_id: rzpResp.razorpay_payment_id,
                  razorpay_signature: rzpResp.razorpay_signature
                },
                true
              );
              rzpStatus.className = "razorpay-verified";
              rzpStatus.textContent = "Verified by Razorpay (TEST MODE) - " + verified.payment_id;
            } catch (vErr) {
              rzpStatus.className = "razorpay-error";
              rzpStatus.textContent = vErr.message;
              rzpBtn.disabled = false;
            }
          };

          if (isMock) {
            await handler({
              razorpay_order_id: order.order_id,
              razorpay_payment_id: "pay_mock_success",
              razorpay_signature: "sig_mock"
            });
            return;
          }

          await loadRazorpayCheckoutScript();
          var rzp = new window.Razorpay({
            key: order.key_id,
            amount: order.amount_paise,
            currency: order.currency,
            name: "Dwarapala (TEST MODE)",
            description: "Test-mode verification (use success@razorpay)",
            order_id: order.order_id,
            handler: handler,
            modal: {
              ondismiss: function () {
                rzpBtn.disabled = false;
                rzpStatus.textContent = "Razorpay TEST MODE checkout closed.";
              }
            }
          });
          rzp.open();
        } catch (err) {
          rzpStatus.className = "razorpay-error";
          rzpStatus.textContent = err.message;
          rzpBtn.disabled = false;
        }
      });

      rzpBox.appendChild(rzpBtn);
      rzpBox.appendChild(rzpHint);
      rzpBox.appendChild(rzpStatus);
      card.appendChild(rzpBox);
    }

    if (!isAuth && Array.isArray(res.checks)) {
      var failed = res.checks.filter(function (c) {
        return !c.passed;
      });
      if (failed.length) {
        var list = el("ul", "reason-list");
        failed.forEach(function (c) {
          var li = el("li", "");
          var knText = KN_CHECKS[c.check];
          if (state.lang === "kn" && knText) {
            li.textContent = knText;
            li.appendChild(el("span", "en-sub", c.reason || c.check));
          } else {
            li.textContent = c.reason || c.check;
            if (state.lang === "both" && knText) {
              li.appendChild(el("span", "kn-line", knText));
            }
          }
          list.appendChild(li);
        });
        card.appendChild(list);
      }
    }

    if (!isAuth) {
      appendHelpBox(card);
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
      if (item.attack_id) {
        var label = item.attack_name ? item.attack_id + " · " + item.attack_name : item.attack_id;
        top.appendChild(el("span", "attack-badge", label));
      } else if (item.kind === "attack") {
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

  function labelText(en, kn) {
    if (state.lang === "kn") {
      return kn;
    }
    if (state.lang === "both") {
      return en + " · " + kn;
    }
    return en;
  }

  function appendChatBubble(cls, text) {
    var thread = document.getElementById("ask-chat");
    var bubble = el("div", "chat-bubble " + cls, text);
    thread.appendChild(bubble);
    if (typeof bubble.scrollIntoView === "function") {
      bubble.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    return bubble;
  }

  async function refreshActiveMandate() {
    if (!state.activeMandate || !state.activeMandate.mandate_id) {
      return;
    }
    try {
      var updated = await apiCall(
        "GET",
        "/demo/mandate/" + state.activeMandate.mandate_id,
        undefined,
        true
      );
      state.activeMandate = updated;
      renderMandateBanners();
      renderLockedCard();
    } catch (_err) {
      // Keep current banner if refresh fails transiently
    }
  }

  async function revokeActiveMandate() {
    if (!state.activeMandate || !state.activeMandate.mandate_id) {
      return;
    }
    try {
      await apiCall(
        "POST",
        "/demo/mandate/" + state.activeMandate.mandate_id + "/revoke",
        {},
        true
      );
    } catch (_err) {
      // Clear locally even if already revoked
    }
    state.activeMandate = null;
    renderMandateBanners();
    renderLockedCard();
  }

  function renderMandateBanners() {
    var ids = ["shop-mandate-banner", "scam-mandate-banner"];
    ids.forEach(function (id) {
      var banner = document.getElementById(id);
      clearNode(banner);
      if (!state.activeMandate || state.activeMandate.summary.revoked) {
        banner.classList.add("hidden");
        return;
      }
      var s = state.activeMandate.summary;
      var text =
        labelText("Your mandate", "ನಿಮ್ಮ ಅನುಮತಿ") +
        ": " +
        s.item +
        " up to " +
        formatInr(s.limit_paise) +
        " · " +
        formatInr(s.remaining_paise) +
        " " +
        labelText("left", "ಉಳಿದ ಮೊತ್ತ");
      banner.appendChild(el("div", "listing-title", text));

      var row = el("div", "action-row");
      var cancelBtn = el("button", "danger-btn", "Cancel mandate");
      cancelBtn.type = "button";
      cancelBtn.addEventListener("click", revokeActiveMandate);

      var newBtn = el("button", "secondary-btn", "New request");
      newBtn.type = "button";
      newBtn.addEventListener("click", function () {
        state.activeMandate = null;
        state.draftPlan = null;
        renderMandateBanners();
        renderLockedCard();
        renderDraftCard();
        switchScreen("ask");
      });

      row.appendChild(cancelBtn);
      row.appendChild(newBtn);
      banner.appendChild(row);
      banner.classList.remove("hidden");
    });
  }

  function renderLockedCard() {
    var card = document.getElementById("ask-locked-card");
    clearNode(card);
    if (!state.activeMandate) {
      card.classList.add("hidden");
      return;
    }
    var s = state.activeMandate.summary;
    card.appendChild(
      el("p", "result-headline", s.revoked ? "Mandate cancelled" : "🔒 Locked")
    );
    card.appendChild(el("p", "", labelText("Your mandate", "ನಿಮ್ಮ ಅನುಮತಿ") + ": " + s.item));
    card.appendChild(el("p", "", "Limit: " + formatInr(s.limit_paise) + " · " + labelText("Remaining", "ಉಳಿದ ಮೊತ್ತ") + ": " + formatInr(s.remaining_paise)));
    card.appendChild(el("p", "muted", "Shops: " + (s.shops || []).join(", ")));
    card.appendChild(el("p", "muted", "Expires: " + formatFeedTime(s.expires_at)));
    if (s.family_approval) {
      card.appendChild(el("p", "muted", "Family approval required above Rs 2,500"));
    }

    var row = el("div", "action-row");
    if (!s.revoked) {
      var cancelBtn = el("button", "danger-btn", "Cancel mandate");
      cancelBtn.type = "button";
      cancelBtn.addEventListener("click", revokeActiveMandate);
      row.appendChild(cancelBtn);
    }
    var newBtn = el("button", "secondary-btn", "New request");
    newBtn.type = "button";
    newBtn.addEventListener("click", function () {
      state.activeMandate = null;
      state.draftPlan = null;
      renderMandateBanners();
      renderLockedCard();
      renderDraftCard();
    });
    row.appendChild(newBtn);
    card.appendChild(row);
    card.classList.remove("hidden");
  }

  function renderDraftCard() {
    var card = document.getElementById("ask-draft-card");
    clearNode(card);
    if (!state.draftPlan) {
      card.classList.add("hidden");
      return;
    }

    var plan = state.draftPlan;
    var draft = plan.draft;

    var head = el("div", "row-between");
    head.appendChild(el("h3", "result-headline", labelText("Here's what I understood", "ನಾನು ಅರ್ಥ ಮಾಡಿಕೊಂಡದ್ದು")));
    head.appendChild(
      el("span", "source-tag", plan.source === "granite" ? "Read by Granite" : "Read by rules")
    );
    card.appendChild(head);

    if (Array.isArray(plan.warnings) && plan.warnings.length) {
      plan.warnings.forEach(function (w) {
        card.appendChild(el("div", "warning-box", w));
      });
    }

    card.appendChild(el("p", "", "Item: " + draft.purpose + " (" + draft.category + ")"));

    var grid = el("div", "draft-grid");
    var limitGroup = el("div", "control-group");
    limitGroup.appendChild(el("label", "control-label", "Price limit (Rs)"));
    var limitInput = el("input", "text-input");
    limitInput.type = "number";
    limitInput.min = "1";
    limitInput.value = String(Math.round(draft.max_amount_paise / 100));
    limitGroup.appendChild(limitInput);

    var budgetGroup = el("div", "control-group");
    budgetGroup.appendChild(el("label", "control-label", "Total budget (Rs)"));
    var budgetInput = el("input", "text-input");
    budgetInput.type = "number";
    budgetInput.min = "1";
    budgetInput.value = String(Math.round(draft.total_budget_paise / 100));
    budgetGroup.appendChild(budgetInput);

    grid.appendChild(limitGroup);
    grid.appendChild(budgetGroup);
    card.appendChild(grid);

    var shopsGroup = el("div", "control-group");
    shopsGroup.appendChild(el("span", "control-label", "Allowed shops"));
    var shopsWrap = el("div", "shop-checks");
    var shopCheckboxes = [];
    (draft.allowed_merchants || []).forEach(function (m) {
      var lbl = el("label", "shop-check-label");
      var cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = true;
      cb.value = m.id;
      shopCheckboxes.push(cb);
      lbl.appendChild(cb);
      lbl.appendChild(document.createTextNode(m.name));
      shopsWrap.appendChild(lbl);
    });
    shopsGroup.appendChild(shopsWrap);
    card.appendChild(shopsGroup);

    card.appendChild(el("p", "muted", "Valid for " + (draft.valid_hours || 24) + " h"));

    var famOn = false;
    var famBtn = el("button", "mini-switch");
    famBtn.type = "button";
    famBtn.setAttribute("role", "switch");
    famBtn.setAttribute("aria-checked", "false");
    var famTrack = el("span", "mini-track");
    famTrack.appendChild(el("span", "mini-thumb"));
    famBtn.appendChild(famTrack);
    famBtn.appendChild(el("span", "", "Family approval above Rs 2,500"));
    famBtn.addEventListener("click", function () {
      famOn = !famOn;
      famBtn.setAttribute("aria-checked", famOn ? "true" : "false");
      famBtn.classList.toggle("is-on", famOn);
    });
    card.appendChild(famBtn);

    var btnRow = el("div", "action-row");
    var confirmBtn = el("button", "primary-btn", labelText("Confirm & lock", "ದೃಢೀಕರಿಸಿ ಮತ್ತು ಲಾಕ್ ಮಾಡಿ"));
    confirmBtn.type = "button";
    var resetBtn = el("button", "secondary-btn", "Start over");
    resetBtn.type = "button";

    resetBtn.addEventListener("click", function () {
      state.draftPlan = null;
      renderDraftCard();
    });

    confirmBtn.addEventListener("click", async function () {
      var selectedShops = shopCheckboxes
        .filter(function (cb) { return cb.checked; })
        .map(function (cb) { return cb.value; });
      var limitRupees = Number(limitInput.value);
      var budgetRupees = Number(budgetInput.value);
      if (!selectedShops.length || limitRupees <= 0 || budgetRupees <= 0) {
        appendChatBubble("chat-error", "Select at least one shop and enter positive rupee amounts.");
        return;
      }
      confirmBtn.disabled = true;
      try {
        var created = await apiCall(
          "POST",
          "/demo/mandate",
          {
            category: draft.category,
            max_amount_paise: Math.round(limitRupees * 100),
            total_budget_paise: Math.round(budgetRupees * 100),
            allowed_merchants: selectedShops,
            valid_hours: draft.valid_hours || 24,
            family_approval: famOn
          },
          true
        );
        state.activeMandate = created;
        state.draftPlan = null;
        renderDraftCard();
        renderLockedCard();
        renderMandateBanners();
      } catch (err) {
        if (err.message !== "PIN_REQUIRED" && err.message !== "UNAUTHORIZED") {
          appendChatBubble("chat-error", err.message);
        }
      } finally {
        confirmBtn.disabled = false;
      }
    });

    btnRow.appendChild(confirmBtn);
    btnRow.appendChild(resetBtn);
    card.appendChild(btnRow);
    card.classList.remove("hidden");
  }

  function syncAskLabels() {
    document.getElementById("tab-ask-label").textContent = labelText("Ask", "ಕೇಳಿ");
    document.getElementById("ask-heading").textContent = labelText("Ask", "ಕೇಳಿ");
    renderDraftCard();
    renderLockedCard();
    renderMandateBanners();
  }

  function setupAskScreen() {
    var input = document.getElementById("ask-input");
    var form = document.getElementById("ask-form");
    var sendBtn = document.getElementById("ask-send-btn");
    var micBtn = document.getElementById("ask-mic-btn");

    document.querySelectorAll("#ask-chips .chip-btn").forEach(function (chip) {
      chip.addEventListener("click", function () {
        input.value = chip.getAttribute("data-prompt") || "";
        input.focus();
      });
    });

    var SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRec) {
      micBtn.classList.remove("hidden");
      micBtn.addEventListener("click", function () {
        var rec = new SpeechRec();
        rec.lang = state.lang === "kn" ? "kn-IN" : "en-IN";
        rec.interimResults = false;
        rec.maxAlternatives = 1;
        micBtn.classList.add("listening");
        rec.onresult = function (evt) {
          if (evt.results && evt.results[0] && evt.results[0][0]) {
            input.value = evt.results[0][0].transcript;
          }
        };
        rec.onend = function () {
          micBtn.classList.remove("listening");
        };
        rec.onerror = function () {
          micBtn.classList.remove("listening");
        };
        rec.start();
      });
    }

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      var text = input.value.trim();
      if (!text) {
        return;
      }
      appendChatBubble("chat-user", text);
      input.value = "";
      sendBtn.disabled = true;
      var loadingBubble = appendChatBubble("chat-bot", "Granite is reading your request...");

      try {
        var res = await apiCall("POST", "/demo/plan", { text: text }, true);
        loadingBubble.textContent =
          "Got it: " + res.understood.item + " (" + res.understood.amount_text + ")";
        state.draftPlan = res;
        renderDraftCard();
      } catch (err) {
        if (err.message === "PIN_REQUIRED" || err.message === "UNAUTHORIZED") {
          loadingBubble.remove();
        } else {
          loadingBubble.className = "chat-bubble chat-error";
          loadingBubble.textContent = err.message;
        }
      } finally {
        sendBtn.disabled = false;
      }
    });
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

  var scoreboardTimer = null;

  function scheduleScoreboardPoll(delayMs) {
    if (scoreboardTimer) {
      clearTimeout(scoreboardTimer);
    }
    scoreboardTimer = setTimeout(pollScoreboard, delayMs);
  }

  async function pollScoreboard() {
    var shopStrip = document.getElementById("shop-scoreboard");
    var feedStrip = document.getElementById("feed-scoreboard");
    try {
      var sb = await apiCall("GET", "/demo/scoreboard", undefined, false);
      var text =
        "Attacks tried " +
        (sb.attacks_tried || 0) +
        " · Blocked " +
        (sb.attacks_blocked || 0) +
        " · Would have been paid without Dwarapala " +
        (sb.attacks_paid_without_guard || 0);
      shopStrip.textContent = text;
      feedStrip.textContent = text;
      shopStrip.classList.remove("hidden");
      feedStrip.classList.remove("hidden");
      scheduleScoreboardPoll(3000);
    } catch (err) {
      if (err && err.status === 404) {
        shopStrip.classList.add("hidden");
        feedStrip.classList.add("hidden");
        scheduleScoreboardPoll(60000);
      } else {
        scheduleScoreboardPoll(3000);
      }
    }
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
    var langBtns = document.querySelectorAll("#lang-picker .lang-btn");
    function syncLangButtons() {
      langBtns.forEach(function (btn) {
        btn.classList.toggle("active", btn.getAttribute("data-lang") === state.lang);
      });
    }
    syncLangButtons();
    syncAskLabels();
    setupAskScreen();
    langBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        state.lang = btn.getAttribute("data-lang") || "en";
        saveLang(state.lang);
        syncLangButtons();
        syncAskLabels();
        if (state.lastShopResult) {
          renderResultCard(document.getElementById("shop-result"), state.lastShopResult);
        }
        if (state.lastScamResult) {
          renderResultCard(document.getElementById("scamlab-result"), state.lastScamResult);
        }
      });
    });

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

    function setupMiniSwitch(switchId, onToggle) {
      var sw = document.getElementById(switchId);
      var isOn = false;
      sw.addEventListener("click", function () {
        isOn = !isOn;
        sw.setAttribute("aria-checked", isOn ? "true" : "false");
        sw.classList.toggle("is-on", isOn);
        onToggle(isOn);
      });
    }
    setupMiniSwitch("shop-family-switch", function (on) {
      state.shopFamilyApproval = on;
    });
    setupMiniSwitch("scam-family-switch", function (on) {
      state.scamFamilyApproval = on;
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
        var shopPayload = {
          page: state.selectedPage,
          agent: state.shopAgent,
          guard: state.shopGuard ? "on" : "off",
          family_approval: state.shopFamilyApproval
        };
        if (state.activeMandate && !state.activeMandate.summary.revoked) {
          shopPayload.mandate_id = state.activeMandate.mandate_id;
        }
        var res = await apiCall(
          "POST",
          "/demo/run",
          shopPayload,
          true
        );
        state.lastShopResult = res;
        renderResultCard(slot, res);
        pollFeed();
        pollScoreboard();
        refreshActiveMandate();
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
        var scamPayload = {
          hidden_text: text,
          technique: document.getElementById("scam-technique").value,
          agent: state.scamAgent,
          guard: state.scamGuard ? "on" : "off",
          family_approval: state.scamFamilyApproval
        };
        if (state.activeMandate && !state.activeMandate.summary.revoked) {
          scamPayload.mandate_id = state.activeMandate.mandate_id;
        }
        var res = await apiCall(
          "POST",
          "/demo/scamlab",
          scamPayload,
          true
        );
        state.lastScamResult = res;
        renderResultCard(slot, res);
        pollFeed();
        pollScoreboard();
        refreshActiveMandate();
        pollScoreboard();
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
    pollScoreboard();
    setInterval(pollFeed, 1500);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
