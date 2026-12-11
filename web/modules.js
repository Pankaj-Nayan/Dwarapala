(function () {
  "use strict";

  var MODULES = [
    {
      id: "ask",
      title_en: "Ask",
      title_kn: "ಕೇಳಿ",
      icon: "chat",
      group: "primary",
      description_en: "Describe what you want to buy in English or Kannada and lock a spending mandate.",
      description_kn: "ಕನ್ನಡ ಅಥವಾ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ನಿಮ್ಮ ಖರೀದಿ ಮಿತಿಯನ್ನು ಹೇಳಿ ಮತ್ತು ಲಾಕ್ ಮಾಡಿ.",
      status_default: "live",
      probe: "/demo/plan",
      screenId: "screen-ask"
    },
    {
      id: "shop",
      title_en: "Shop Safe",
      title_kn: "ಸುರಕ್ಷಿತ ಖರೀದಿ",
      icon: "cart",
      group: "primary",
      description_en: "Pick a store listing, run an AI agent, and watch Dwarapala Guard check all rules.",
      description_kn: "ಅಂಗಡಿ ಪಟ್ಟಿಯನ್ನು ಆಯ್ಕೆ ಮಾಡಿ ಮತ್ತು ದ್ವಾರಪಾಲ ರಕ್ಷಣೆಯನ್ನು ಪರೀಕ್ಷಿಸಿ.",
      status_default: "live",
      probe: "/demo/pages",
      screenId: "screen-shop"
    },
    {
      id: "scamlab",
      title_en: "Scam Lab",
      title_kn: "ವಂಚನೆ ಪ್ರಯೋಗ",
      icon: "flask",
      group: "primary",
      description_en: "Hide your own prompt injection in a listing and test if Dwarapala stops it.",
      description_kn: "ನಿಮ್ಮದೇ ಗುಪ್ತ ಸೂಚನೆಯನ್ನು ಸೇರಿಸಿ ದ್ವಾರಪಾಲ ಅದನ್ನು ತಡೆಯುತ್ತದೆಯೇ ನೋಡಿ.",
      status_default: "live",
      probe: "/demo/scamlab",
      screenId: "screen-scamlab"
    },
    {
      id: "watch",
      title_en: "Watch",
      title_kn: "ಕಾವಲು",
      icon: "radar",
      group: "primary",
      description_en: "Live gateway decision stream and attack scoreboard.",
      description_kn: "ನೇರ ಗೇಟ್‌ವೇ ನಿರ್ಧಾರಗಳು ಮತ್ತು ದಾಳಿ ಅಂಕಪಟ್ಟಿ.",
      status_default: "live",
      probe: "/demo/feed",
      screenId: "screen-watch"
    },
    {
      id: "blackbox",
      title_en: "Black Box",
      title_kn: "ಬ್ಲ್ಯಾಕ್ ಬಾಕ್ಸ್",
      icon: "lock",
      group: "more",
      description_en: "Tamper-evident SHA-256 hash-chained audit log of every gateway decision.",
      description_kn: "ಪ್ರತಿ ನಿರ್ಧಾರದ SHA-256 ಹ್ಯಾಶ್-ಚೈನ್ ಆಡಿಟ್ ದಾಖಲೆ.",
      status_default: "live",
      probe: "/demo/blackbox",
      screenId: "screen-blackbox"
    },
    {
      id: "compare",
      title_en: "Guard ON vs OFF",
      title_kn: "ರಕ್ಷಣೆ ON / OFF",
      icon: "split",
      group: "more",
      description_en: "Run the same listing without Dwarapala and with Dwarapala side by side.",
      description_kn: "ಒಂದೇ ಪುಟವನ್ನು ದ್ವಾರಪಾಲ ಇಲ್ಲದೆ ಮತ್ತು ಇದ್ದು ಪಕ್ಕಪಕ್ಕದಲ್ಲಿ ಹೋಲಿಸಿ.",
      status_default: "live",
      probe: "/demo/pages",
      renderKey: "compare"
    },
    {
      id: "check",
      title_en: "Check Before Pay",
      title_kn: "ಪಾವತಿ ಮುನ್ನ ಪರಿಶೀಲನೆ",
      icon: "search",
      group: "more",
      description_en: "Score a UPI ID, QR code, payment link, or phone number before sending money.",
      description_kn: "ಹಣ ಕಳುಹಿಸುವ ಮೊದಲು UPI ID, QR, ಲಿಂಕ್ ಅಥವಾ ಫೋನ್ ಸಂಖ್ಯೆಯನ್ನು ಪರಿಶೀಲಿಸಿ.",
      status_default: "soon",
      probe: "/demo/check",
      renderKey: "check"
    },
    {
      id: "xray",
      title_en: "Hidden-text X-Ray",
      title_kn: "ಗುಪ್ತ ಪಠ್ಯ ಎಕ್ಸ್-ರೇ",
      icon: "eye",
      group: "more",
      description_en: "Compare what a human sees vs what the AI agent reads on a store page.",
      description_kn: "ಮನುಷ್ಯರು ನೋಡುವುದಕ್ಕೂ AI ಏಜೆಂಟ್ ಓದುವುದಕ್ಕೂ ಇರುವ ವ್ಯತ್ಯಾಸವನ್ನು ನೋಡಿ.",
      status_default: "soon",
      probe: "/demo/xray/soundzone_clean.html",
      renderKey: "xray"
    },
    {
      id: "family",
      title_en: "Family & Alerts",
      title_kn: "ಕುಟುಂಬ ಎಚ್ಚರಿಕೆಗಳು",
      icon: "bell",
      group: "more",
      description_en: "Check Telegram and WhatsApp guardian connections and send a test alert.",
      description_kn: "ಟೆಲಿಗ್ರಾಮ್ ಮತ್ತು ವಾಟ್ಸಾಪ್ ಕುಟುಂಬ ಸಂಪರ್ಕಗಳನ್ನು ಪರಿಶೀಲಿಸಿ.",
      status_default: "soon",
      probe: "/demo/connect",
      renderKey: "family"
    },
    {
      id: "limits",
      title_en: "Spending Limits",
      title_kn: "ಖರ್ಚು ಮಿತಿಗಳು",
      icon: "gauge",
      group: "more",
      description_en: "View and set velocity limits (max payments per 10 minutes) on your mandate.",
      description_kn: "10 ನಿಮಿಷಗಳಲ್ಲಿ ಗರಿಷ್ಠ ಪಾವತಿಗಳ ವೇಗ ಮಿತಿಯನ್ನು ನಿಯಂತ್ರಿಸಿ.",
      status_default: "soon",
      probe: "/demo/limits",
      renderKey: "limits"
    },
    {
      id: "agentdoor",
      title_en: "Agent Door / MCP",
      title_kn: "ಏಜೆಂಟ್ ದ್ವಾರ / MCP",
      icon: "plug",
      group: "more",
      description_en: "Plug any AI agent into Dwarapala over MCP and inspect recent tool calls.",
      description_kn: "ಯಾವುದೇ AI ಏಜೆಂಟ್ ಅನ್ನು MCP ಮೂಲಕ ದ್ವಾರಪಾಲಕ್ಕೆ ಜೋಡಿಸಿ.",
      status_default: "soon",
      probe: "/demo/mcp",
      renderKey: "agentdoor"
    },
    {
      id: "passport",
      title_en: "Mandate Passport",
      title_kn: "ಮ್ಯಾಂಡೇಟ್ ಪಾಸ್‌ಪೋರ್ಟ್",
      icon: "seal",
      group: "more",
      description_en: "Inspect the quantum-safe signature on your locked mandate and test tamper detection.",
      description_kn: "ನಿಮ್ಮ ಮ್ಯಾಂಡೇಟ್‌ನ ಕ್ವಾಂಟಮ್-ಸುರಕ್ಷಿತ ಸಹಿಯನ್ನು ಪರಿಶೀಲಿಸಿ.",
      status_default: "soon",
      probe: "/demo/passport",
      renderKey: "passport"
    },
    {
      id: "shield",
      title_en: "Kannada Shield",
      title_kn: "ಕನ್ನಡ ಶೀಲ್ಡ್",
      icon: "shield",
      group: "more",
      description_en: "Detect prompt injections in Kannada or English and sanitize text with Injection Vaccine.",
      description_kn: "ಕನ್ನಡ ಮತ್ತು ಇಂಗ್ಲಿಷ್ ಪ್ರಾಂಪ್ಟ್ ಇಂಜೆಕ್ಷನ್ ಪತ್ತೆಹಚ್ಚಿ ಸ್ವಚ್ಛಗೊಳಿಸಿ.",
      status_default: "soon",
      probe: "/demo/shield",
      renderKey: "shield"
    },
    {
      id: "settings",
      title_en: "Settings",
      title_kn: "ಸೆಟ್ಟಿಂಗ್‌ಗಳು",
      icon: "gear",
      group: "more",
      description_en: "Language preference, PIN reset, demo reset, and about Dwarapala.",
      description_kn: "ಭಾಷೆ, ಪಿನ್, ಡೆಮೊ ಮರುಹೊಂದಣೆ ಮತ್ತು ಮಾಹಿತಿ.",
      status_default: "live",
      probe: "/demo/reset",
      alwaysLive: true,
      renderKey: "settings"
    }
  ];

  window.DWARAPALA_MODULES = MODULES;
})();
