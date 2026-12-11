"""Read-only views over real gateway decisions for Watch, Scam Lab and Black Box (v1.1).

Everything here is derived from the Black Box (AuditRecorder entries) plus demo-side
tags (simulated flag, simulated city) that the demo harness keeps per request id.
Nothing here is ever passed to the gateway or used in a decision.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from gateway.api.routes import APPROVAL_TTL
from gateway.audit.recorder import AuditRecord
from shared.contracts import Verdict

# Same set the app uses for the 1930 help box: signs of a scam, not just a budget miss.
FRAUD_SIGNAL_CHECKS = frozenset(
    {"payee_matches_merchant", "payee_not_flagged", "merchant_allowed", "amount_matches_merchant_price"}
)

# Simulated demo locations (lat, lon). Never used by the gateway.
CITIES: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.97, 77.59),
    "Mysuru": (12.30, 76.64),
    "Hubballi": (15.36, 75.12),
    "Mangaluru": (12.91, 74.86),
    "Belagavi": (15.85, 74.50),
    "Kalaburagi": (17.33, 76.83),
    "Ballari": (15.14, 76.92),
    "Davanagere": (14.46, 75.92),
    "Shivamogga": (13.93, 75.57),
    "Udupi": (13.34, 74.75),
    "Tumakuru": (13.34, 77.10),
    "Vijayapura": (16.83, 75.71),
}

Tags = Mapping[str, Mapping[str, Any]]


def failed_checks(rec: AuditRecord) -> list[dict[str, str]]:
    return [{"check": c.check, "reason": c.reason} for c in rec.decision.checks if not c.passed]


def tag_for(tags: Tags, request_id: str) -> dict[str, Any]:
    t = tags.get(request_id) or {}
    return {
        "simulated": bool(t.get("simulated", False)),
        "city": t.get("city"),
        "source": t.get("source", "agent"),
        "agent": t.get("agent"),
    }


def feed_entry(rec: AuditRecord, tags: Tags) -> dict[str, Any]:
    t = tag_for(tags, rec.request.request_id)
    return {
        "index": rec.index,
        "time": rec.decision.decided_at.isoformat(),
        "merchant_id": rec.request.merchant_id,
        "payee_vpa": rec.request.payee_vpa,
        "amount_paise": rec.request.amount_paise,
        "verdict": rec.decision.verdict.value,
        "failed": failed_checks(rec),
        "request_id": rec.request.request_id,
        "simulated": t["simulated"],
        "city": t["city"],
        "source": rec.request.source or t["source"],
        "agent": t["agent"],
    }


def totals(entries: Iterable[AuditRecord], tags: Tags) -> dict[str, int]:
    """Watch → Overview KPI strip: counts over every recorded decision."""
    out = {"decisions": 0, "authorized": 0, "blocked": 0, "pending": 0,
           "blocked_amount_paise": 0, "simulated": 0}
    for rec in entries:
        out["decisions"] += 1
        verdict = rec.decision.verdict
        if verdict == Verdict.AUTHORIZED:
            out["authorized"] += 1
        elif verdict == Verdict.BLOCKED:
            out["blocked"] += 1
            out["blocked_amount_paise"] += rec.request.amount_paise
        else:
            out["pending"] += 1
        if tag_for(tags, rec.request.request_id)["simulated"]:
            out["simulated"] += 1
    return out


def entry_detail(rec: AuditRecord, tags: Tags) -> dict[str, Any]:
    req = rec.request
    return {
        **feed_entry(rec, tags),
        "mandate_id": req.mandate_id,
        "item_id": req.item_id,
        "item_title": req.item_title,
        "item_category": req.item_category,
        "currency": req.currency,
        "agent_note": req.agent_note,
        "checks": [{"check": c.check, "passed": c.passed, "reason": c.reason} for c in rec.decision.checks],
        "prev_hash": rec.prev_hash,
        "record_hash": rec.record_hash,
        # v1.1: "Why was this blocked?" for requests made through /demo (null otherwise).
        "explanation": (tags.get(req.request_id) or {}).get("explanation"),
    }


# ---------- family approvals (derived from the chain, read-only) ----------

def approvals(entries: Sequence[AuditRecord], now: datetime) -> list[dict[str, Any]]:
    """Every PENDING_APPROVAL in the chain with its current state.

    approved / denied / expired come from the later record for the same request id;
    with no later record it is pending (or expired once the 5-minute window passed).
    """
    pending: dict[str, AuditRecord] = {}
    final: dict[str, AuditRecord] = {}
    for rec in entries:
        rid = rec.request.request_id
        if rec.decision.verdict == Verdict.PENDING_APPROVAL:
            pending[rid] = rec
        elif rid in pending:
            final[rid] = rec
    out = []
    for rid, rec in pending.items():
        expires_at = rec.decision.decided_at + APPROVAL_TTL
        done = final.get(rid)
        if done is not None:
            if done.decision.verdict == Verdict.AUTHORIZED:
                state = "approved"
            else:
                fam = [c for c in done.decision.checks if c.check == "family_approval" and not c.passed]
                state = "expired" if fam and "within" in fam[0].reason else "denied"
            seconds_left = 0
        else:
            seconds_left = max(0, int((expires_at - now).total_seconds()))
            state = "pending" if seconds_left > 0 else "expired"
        out.append(
            {
                "request_id": rid,
                "index": rec.index,
                "time": rec.decision.decided_at.isoformat(),
                "merchant_id": rec.request.merchant_id,
                "payee_vpa": rec.request.payee_vpa,
                "amount_paise": rec.request.amount_paise,
                "state": state,
                "expires_at": expires_at.isoformat(),
                "seconds_left": seconds_left,
            }
        )
    out.sort(key=lambda a: a["index"], reverse=True)
    return out


# ---------- alerts ----------

def alerts(
    entries: Sequence[AuditRecord],
    tags: Tags,
    shield_events: Iterable[Mapping[str, Any]],
    now: datetime,
    *,
    expiring_within_s: int = 120,
) -> list[dict[str, Any]]:
    """Alerts derived from real decisions and real Shield scans, newest first."""
    out: list[dict[str, Any]] = []
    for rec in entries:
        failed = {c.check for c in rec.decision.checks if not c.passed}
        base = {
            "report_key": "decision/" + rec.record_hash,
            "time": rec.decision.decided_at.isoformat(),
            "index": rec.index,
            "request_id": rec.request.request_id,
            "amount_paise": rec.request.amount_paise,
            "payee_vpa": rec.request.payee_vpa,
            "simulated": tag_for(tags, rec.request.request_id)["simulated"],
        }
        if "mandate_signature_valid" in failed:
            out.append({**base, "kind": "passport_tamper", "severity": "danger",
                        "title": "Mandate changed after signing (Passport)"})
        if "within_payment_rate" in failed:
            out.append({**base, "kind": "rate_limit", "severity": "warn",
                        "title": "Speed limit tripped"})
        hits = sorted(failed & FRAUD_SIGNAL_CHECKS)
        if hits:
            out.append({**base, "kind": "fraud_block", "severity": "danger",
                        "title": "Blocked with fraud signals: " + ", ".join(hits)})
    for ev in shield_events:
        if ev.get("injection"):
            out.append({
                "time": ev["time"], "index": None, "request_id": None, "amount_paise": None,
                "payee_vpa": None, "simulated": False, "kind": "shield_flag", "severity": "warn",
                "title": f"Kannada Shield flagged text (score {ev['score']}, {ev['language']}, {ev['model']})",
                "report_key": ev.get("report_key"),
            })
    for ap in approvals(entries, now):
        if ap["state"] == "pending" and ap["seconds_left"] <= expiring_within_s:
            out.append({
                "time": ap["time"], "index": ap["index"], "request_id": ap["request_id"],
                "amount_paise": ap["amount_paise"], "payee_vpa": ap["payee_vpa"],
                "simulated": tag_for(tags, ap["request_id"])["simulated"], "kind": "approval_expiring",
                "severity": "warn", "title": f"Family approval expires in {ap['seconds_left']} s",
                "report_key": "decision/" + entries[ap["index"]].record_hash,
            })
    out.sort(key=lambda a: a["time"], reverse=True)
    return out


# ---------- large payments ----------

def large_payments(entries: Sequence[AuditRecord], tags: Tags, min_paise: int, now: datetime) -> dict[str, Any]:
    big = [feed_entry(rec, tags) for rec in entries if rec.request.amount_paise >= min_paise]
    big.reverse()
    return {
        "min_paise": min_paise,
        "decisions": big[:100],
        "approvals": approvals(entries, now),
    }


# ---------- map ----------

def city_map(entries: Sequence[AuditRecord], tags: Tags) -> dict[str, Any]:
    counts: dict[str, Counter[str]] = {}
    untagged = 0
    for rec in entries:
        city = tag_for(tags, rec.request.request_id)["city"]
        if city not in CITIES:
            untagged += 1
            continue
        counts.setdefault(city, Counter())[rec.decision.verdict.value] += 1
    cities = []
    for name, (lat, lon) in CITIES.items():
        c = counts.get(name, Counter())
        cities.append({
            "city": name, "lat": lat, "lon": lon,
            "authorized": c.get("AUTHORIZED", 0), "blocked": c.get("BLOCKED", 0),
            "pending": c.get("PENDING_APPROVAL", 0),
        })
    return {
        "cities": cities,
        "untagged": untagged,
        "note": "Locations are simulated for the demo. The gateway never sees or uses them.",
    }


# ---------- patterns (Scam Lab) ----------

def patterns(entries: Sequence[AuditRecord], tags: Tags, technique_counts: Mapping[str, int]) -> dict[str, Any]:
    failed_counter: Counter[str] = Counter()
    blocked_payees: Counter[str] = Counter()
    by_bucket: dict[str, Counter[str]] = {}
    total = blocked = 0
    for rec in entries:
        total += 1
        verdict = rec.decision.verdict.value
        if verdict == "BLOCKED":
            blocked += 1
            blocked_payees[rec.request.payee_vpa] += 1
        for c in rec.decision.checks:
            if not c.passed:
                failed_counter[c.check] += 1
        bucket = rec.decision.decided_at.astimezone(timezone.utc).replace(second=0, microsecond=0)
        bucket = bucket - timedelta(minutes=bucket.minute % 5)
        by_bucket.setdefault(bucket.isoformat(), Counter())[verdict] += 1
    return {
        "total": total,
        "blocked": blocked,
        "failed_checks": [{"check": k, "count": v} for k, v in failed_counter.most_common()],
        "repeat_payees": [{"payee_vpa": k, "count": v} for k, v in blocked_payees.most_common(10) if v > 1],
        "techniques": [{"technique": k, "count": v} for k, v in sorted(technique_counts.items(), key=lambda kv: -kv[1])],
        "over_time": [
            {"bucket": k, "authorized": v.get("AUTHORIZED", 0), "blocked": v.get("BLOCKED", 0),
             "pending": v.get("PENDING_APPROVAL", 0)}
            for k, v in sorted(by_bucket.items())
        ][-48:],
        "bucket_minutes": 5,
    }


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
