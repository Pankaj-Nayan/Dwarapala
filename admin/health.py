"""Bounded, cached health observations with credential-free request counters."""
import json
import os
import time
import urllib.request
from collections import deque
from datetime import datetime, timezone
from threading import Lock

from agent.llm import DEFAULT_MODEL, DEFAULT_OLLAMA_URL
from demo_harness.shield import DEFAULT_GUARDIAN_MODEL
from payment_sandbox.sandbox import list_transactions


def model_status():
    agent = os.environ.get("DWARAPALA_AGENT_MODEL", DEFAULT_MODEL)
    guardian = os.environ.get("DWARAPALA_GUARDIAN_MODEL", DEFAULT_GUARDIAN_MODEL)
    available = []
    reachable = False
    try:
        base = os.environ.get("OLLAMA_URL", DEFAULT_OLLAMA_URL).rstrip("/")
        with urllib.request.urlopen(base + "/api/tags", timeout=1.5) as response:
            data = json.loads(response.read(1024 * 1024))
        available = [row["name"] for row in data["models"] if isinstance(row.get("name"), str)]
        reachable = True
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"ollama_reachable": reachable, "pulled_models": available,
            "agent": {"name": agent, "available": agent in available},
            "guardian": {"name": guardian, "available": guardian in available},
            "deterministic_engines": ["Gateway policy", "Check Before Pay", "Shield rules", "Planner fallback"],
            "retraining": False}


class Health:
    def __init__(self):
        self.started = time.monotonic()
        self.lock = Lock()
        self.probe_lock = Lock()
        self.requests = 0
        self.errors = 0
        self.recent = deque(maxlen=30)
        self.cached = None
        self.checked = 0.0

    def record(self, scope, status):
        with self.lock:
            self.requests += 1
            if status >= 400:
                self.errors += 1
                route = getattr(scope.get("route"), "path", "[unmatched]")
                self.recent.append({"at": datetime.now(timezone.utc).isoformat(), "route": route,
                                    "status": status, "message": "Request failed"})

    def snapshot(self, app):
        with self.probe_lock:
            if self.cached is None or time.monotonic() - self.checked >= 60:
                self.cached = {"models": model_status(), "ml_dsa": app.state.passport.self_test(),
                               "checked_at": datetime.now(timezone.utc).isoformat()}
                self.checked = time.monotonic()
            probes = dict(self.cached)
        ok, bad = app.state.audit.verify_chain()
        notifier = app.state.notifier
        razorpay = bool(os.environ.get("RAZORPAY_KEY_ID", "").startswith("rzp_test_") and os.environ.get("RAZORPAY_KEY_SECRET"))
        with self.lock:
            counters = {"requests": self.requests, "errors": self.errors, "recent_errors": list(self.recent)}
        return {**probes, **counters, "uptime_seconds": round(time.monotonic() - self.started, 2),
                "model_providers": app.state.model_providers,
                "gateway": {"status": "Responding", "trusted_registry_loaded": bool(app.state.registry)},
                "sandbox": {"status": "Available", "mode": "SIMULATED", "transactions": len(list_transactions())},
                "blackbox": {"ok": ok, "first_bad_index": bad, "count": len(app.state.audit.entries())},
                "telegram": {"status": "Configured" if notifier and notifier.enabled else "Not configured",
                             "last_poll": getattr(notifier, "last_poll", None)},
                "razorpay": {"status": "Configured" if razorpay else "Not configured", "mode": "test", "remote_checked": False},
                "mcp": {"status": "Running" if getattr(app.state, "mcp_running", False) else "Not running"}}


class Monitor:
    def __init__(self, app, health):
        self.app = app
        self.health = health

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status = 500

        async def counted(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, counted)
        finally:
            self.health.record(scope, status)
