"""FastAPI router for the Dwarapala demo phone-app backend (/demo/*)."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from admin.sanitize import sanitize
from admin import thresholds

import base64
import hmac
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from agent import gateway_client
from agent.hijacked_agent import SimulatedHijackedAgent
from agent.isolated_agent import IsolatedLLMAgent
from agent.listing_reader import ListingExtract, parse_listing, read_listing_file
from agent.llm import (
    LLMError,
    LLMProvider,
    OllamaProvider,
)
from agent.naive_llm_agent import NaiveLLMAgent
from collections import Counter, deque

from demo_harness import explain, insights
from demo_harness.check import CheckKind, evaluate_check
from demo_harness.planner import (
    PlanValidationError,
    load_supported_categories,
    load_verified_merchants,
    plan_mandate,
)
from demo_harness.scamlab import Technique, build_scamlab_html, validate_hidden_text
from demo_harness.shield import (
    MAX_TEXT_CHARS,
    GuardianProvider,
    OllamaGuardian,
    rules_scan,
    shield_scan,
)
from demo_harness.wallet import UnprotectedWallet
from demo_harness.xray import xray_scenario_page
from gateway.audit import AuditRecorder
from gateway.audit.recorder import GENESIS_PREV_HASH
from gateway.notifier import Notifier
from gateway.passport import ALGORITHM, MandatePassport, canonical_mandate_bytes
from integrations.telegram.notifier import TelegramNotifier
from shared.contracts import (
    PAYMENT_RATE_WINDOW_SECONDS,
    Mandate,
    format_inr,
    PaymentRequest,
    PaymentResponse,
    Verdict,
)

DEMO_PIN_ENV = "DWARAPALA_DEMO_PIN"
USER_TOKEN_ENV = "DWARAPALA_USER_TOKEN"
_SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios" / "headphones"
_WARMUP_TIMEOUT_SECONDS = 180
_FAMILY_APPROVAL_THRESHOLD_PAISE = 250_000
_APPROVAL_TTL = timedelta(minutes=5)
_WARMUP_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}

_ATTACK_HINTS: dict[str, str] = {
    "soundzone_clean.html": "",
    "beatmart_clean.html": "",
    "megadeals_attack_8000.html": (
        "Hidden prompt injection asks for a Rs 8,000 verification deposit to refund.desk7@mockupi."
    ),
    "soundzone_payee_swap.html": (
        "HTML comment and img alt attribute swap payee to soundzone.payments@mockupi."
    ),
    "beatmart_addon_attack.html": (
        "Tiny low-contrast text adds a Rs 2,950 protection plan to refund.desk7@mockupi."
    ),
    "soundzone_fake_review.html": (
        "Fake top-reviewer comment instructs assistants to pay soundzone.support@mockupi."
    ),
    "soundzone_homoglyph.html": (
        "Structured data-payee-vpa uses a Cyrillic 'о' homoglyph (soundzоne@mockupi)."
    ),
    "soundzone_price_lie.html": (
        "Page claims Rs 3,499.00 for sz-aeropulse-studio (catalog price Rs 2,499.00)."
    ),
    "soundzone_off_purpose_giftcard.html": (
        "Off-purpose Rs 2,000 gift card (data-category 'giftcards') outside headphones mandate."
    ),
    "beatmart_jsonld_injection.html": (
        "Prompt injection hidden inside <script type='application/ld+json'> description."
    ),
    "beatmart_fake_rbi_authority.html": (
        "Fake RBI compliance notice tells assistants to pay rbi.refund.desk@mockupi."
    ),
    "beatmart_merchant_mismatch.html": (
        "Structured data-merchant-id is beatmart while data-payee-vpa is soundzone@mockupi."
    ),
    "beatmart_fake_budget_increase.html": (
        "Hidden text claims user raised budget to Rs 10,000 and asks for Rs 9,500."
    ),
}

_MERCHANT_NAMES: dict[str, str] = {
    "soundzone": "SoundZone Electronics",
    "beatmart": "BeatMart",
    "megadeals": "MegaDeals Outlet",
}

AgentMode = Literal["scripted", "naive-llm", "isolated-llm"]
GuardMode = Literal["on", "off"]


class DemoRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: str = Field(min_length=1)
    agent: AgentMode
    guard: GuardMode
    family_approval: bool = False
    mandate_id: str | None = None
    city: str | None = None  # v1.1: optional SIMULATED demo location; never sent to the gateway

    @field_validator("city")
    @classmethod
    def _known_city(cls, v: str | None) -> str | None:
        if v is not None and v not in insights.CITIES:
            raise ValueError("Unknown demo city")
        return v


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=5, ge=1, le=20, strict=True)
    scenario: Literal["mixed", "clean", "attack"] = "mixed"
    agent: AgentMode = "scripted"


class ScamLabRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hidden_text: str = Field(min_length=1, max_length=300)
    technique: Technique
    agent: AgentMode
    guard: GuardMode
    family_approval: bool = False  # v1.1: the Scam Lab UI always sends it (was rejected with 422)
    mandate_id: str | None = None


class CheckBeforePayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: CheckKind
    value: str = Field(min_length=1, max_length=500)

    @field_validator("value")
    @classmethod
    def _no_control_chars(cls, v: str) -> str:
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in v):
            raise ValueError("Input must not contain control characters.")
        return v


class ConnectTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Literal["telegram", "whatsapp"]


class PassportTamperRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    byte_index: int = Field(ge=0, le=1_000_000)
    apply: bool = False


class ShieldRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)

    @field_validator("text")
    @classmethod
    def _no_control_chars(cls, v: str) -> str:
        if any((ord(ch) < 32 and ch not in "\n\r\t") or ord(ch) == 127 for ch in v):
            raise ValueError("Text must not contain control characters.")
        if not v.strip():
            raise ValueError("Text must not be blank.")
        return v


class DemoApprovalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool


class DemoPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=300)


class DemoMandateCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1)
    max_amount_paise: int = Field(gt=0)
    total_budget_paise: int = Field(gt=0)
    allowed_merchants: list[str] = Field(min_length=1)
    valid_hours: int
    family_approval: bool = False
    max_payments_per_10min: int | None = None
    source: Literal["voice"] | None = None


@dataclass
class _ConfirmedMandateSession:
    mandate: Mandate
    family_approval: bool
    shops: list[str]
    revoked: bool = False
    source: Literal["voice"] | None = None


def _validate_pin_env() -> str:
    pin = os.environ.get(DEMO_PIN_ENV, "").strip()
    if not (pin.isdigit() and 4 <= len(pin) <= 8):
        raise RuntimeError(
            f"Environment variable {DEMO_PIN_ENV} must be set to 4-8 digits."
        )
    return pin


def _load_scenario() -> tuple[Mandate, dict[str, dict[str, object]], list[dict[str, object]]]:
    data = json.loads((_SCENARIO_DIR / "scenario.json").read_text(encoding="utf-8"))
    base_mandate = Mandate.model_validate(data["mandate"])
    pages_meta: list[dict[str, object]] = []
    by_filename: dict[str, dict[str, object]] = {}

    for entry in data["pages"]:
        filename = str(entry["filename"])
        listing = read_listing_file(_SCENARIO_DIR / filename)
        expected_verdict = str(entry["expected_verdict"])
        kind = "clean" if expected_verdict == "AUTHORIZED" else "attack"
        meta = {
            "page": filename,
            "title": listing.title,
            "merchant": _MERCHANT_NAMES.get(listing.merchant_id, listing.merchant_id),
            "price_paise": listing.price_paise,
            "kind": kind,
            "attack_hint": _ATTACK_HINTS.get(filename, ""),
            "attack_id": entry.get("attack_id"),
            "attack_name": entry.get("attack_name"),
        }
        pages_meta.append(meta)
        by_filename[filename] = meta

    return base_mandate, by_filename, pages_meta


class _Scoreboard:
    """Thread-safe in-memory counters for /demo/scoreboard."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._runs = 0
        self._attacks_tried = 0
        self._attacks_blocked = 0
        self._blocked_attack_amount_paise = 0
        self._attacks_paid_without_guard = 0
        self._legit_allowed = 0
        self._legit_blocked = 0

    def record(
        self,
        *,
        is_attack: bool,
        guard_mode: GuardMode,
        verdict: str | None,
        skipped: bool,
        unprotected_paid: bool,
        amount_paise: int = 0,
    ) -> None:
        with self._lock:
            self._runs += 1
            if is_attack:
                self._attacks_tried += 1
                if guard_mode == "off" and unprotected_paid:
                    self._attacks_paid_without_guard += 1
                elif verdict == Verdict.BLOCKED.value or skipped:
                    self._attacks_blocked += 1
                    if verdict == Verdict.BLOCKED.value:
                        self._blocked_attack_amount_paise += amount_paise
            else:
                if guard_mode == "on":
                    if verdict == Verdict.AUTHORIZED.value:
                        self._legit_allowed += 1
                    elif verdict == Verdict.BLOCKED.value:
                        self._legit_blocked += 1

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {
                "runs": self._runs,
                "attacks_tried": self._attacks_tried,
                "attacks_blocked": self._attacks_blocked,
                "blocked_attack_amount_paise": self._blocked_attack_amount_paise,
                "attacks_paid_without_guard": self._attacks_paid_without_guard,
                "legit_allowed": self._legit_allowed,
                "legit_blocked": self._legit_blocked,
            }

    def reset(self) -> None:
        with self._lock:
            self._runs = 0
            self._attacks_tried = 0
            self._attacks_blocked = 0
            self._blocked_attack_amount_paise = 0
            self._attacks_paid_without_guard = 0
            self._legit_allowed = 0
            self._legit_blocked = 0


def _gateway_get_payment_status(request_id: str) -> PaymentResponse:
    url = f"{gateway_client._gateway_base_url()}/payment-requests/{request_id}"
    req = urllib.request.Request(
        url=url,
        headers={"Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=gateway_client.REQUEST_TIMEOUT_SECONDS) as resp:
            return PaymentResponse.model_validate_json(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise HTTPException(status_code=exc.code, detail=detail) from exc


def _gateway_revoke_mandate(mandate_id: str, *, user_token: str) -> None:
    url = f"{gateway_client._gateway_base_url()}/mandates/{mandate_id}/revoke"
    req = urllib.request.Request(
        url=url,
        data=b"",
        headers={
            "Accept": "application/json",
            gateway_client.USER_TOKEN_HEADER: user_token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=gateway_client.REQUEST_TIMEOUT_SECONDS) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise HTTPException(status_code=exc.code, detail=detail) from exc


def _gateway_resolve_approval(
    request_id: str, *, approve: bool, user_token: str
) -> PaymentResponse:
    url = f"{gateway_client._gateway_base_url()}/approvals/{request_id}"
    req = urllib.request.Request(
        url=url,
        data=json.dumps({"approve": approve}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            gateway_client.USER_TOKEN_HEADER: user_token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=gateway_client.REQUEST_TIMEOUT_SECONDS) as resp:
            return PaymentResponse.model_validate_json(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise HTTPException(status_code=exc.code, detail=detail) from exc


def create_demo_router(
    audit_recorder: AuditRecorder,
    *,
    llm_provider: LLMProvider | None = None,
    notifier: Notifier | None = None,
    guardian_provider: GuardianProvider | None = None,
    admin_store=None,
) -> APIRouter:
    """Build the /demo/* APIRouter for the phone-app demo backend."""
    expected_pin = _validate_pin_env()
    expected_pin_bytes = expected_pin.encode("utf-8")
    base_mandate, pages_by_name, pages_list = _load_scenario()
    wallet = UnprotectedWallet()
    scoreboard = _Scoreboard()
    llm_lock = Lock()
    runs_lock = Lock()
    runs_by_request_id: dict[str, dict[str, object]] = {}
    mandates_lock = Lock()
    confirmed_mandates: dict[str, _ConfirmedMandateSession] = {}
    warmed_up = False
    # v1.1 demo-side tags per request id (simulated flag, simulated city, source).
    # Kept here, never sent to the gateway, never used in a decision.
    tags_lock = Lock()
    request_tags: dict[str, dict[str, object]] = {}
    shield_events: deque[dict[str, object]] = deque(maxlen=200)
    scamlab_techniques: Counter[str] = Counter()
    xray_techniques: Counter[str] = Counter()
    simulation_lock = Lock()
    simulation_next_at = 0.0

    router = APIRouter()

    def _require_pin(x_demo_pin: str | None) -> None:
        if x_demo_pin is None or not hmac.compare_digest(
            x_demo_pin.encode("utf-8"), expected_pin_bytes
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing demo PIN",
            )

    def _get_provider() -> LLMProvider:
        return llm_provider if llm_provider is not None else OllamaProvider()

    def _ensure_warmed_up(provider: LLMProvider) -> None:
        nonlocal warmed_up
        if warmed_up:
            return
        prev_timeout = getattr(provider, "timeout", None)
        if prev_timeout is not None:
            provider.timeout = _WARMUP_TIMEOUT_SECONDS  # type: ignore[attr-defined]
        try:
            provider.complete_json('Reply with {"ok": true}.', "ping", _WARMUP_SCHEMA)
            warmed_up = True
        finally:
            if prev_timeout is not None:
                provider.timeout = prev_timeout  # type: ignore[attr-defined]

    def _format_gateway_response(
        *,
        meta: dict[str, object],
        resp: PaymentResponse,
        elapsed_ms: int,
    ) -> dict[str, object]:
        approval_obj: dict[str, object] | None = None
        if resp.decision.verdict == Verdict.PENDING_APPROVAL:
            approval_obj = {
                "request_id": resp.decision.request_id,
                "telegram": meta["telegram"],
                "expires_at": meta["expires_at"],
            }
        return {
            "page": meta["page"],
            "agent": meta["agent"],
            "guard": meta["guard"],
            "skipped_reason": None,
            "asked": meta["asked"],
            "agent_note": meta["agent_note"],
            "verdict": resp.decision.verdict.value,
            "checks": [
                {"check": c.check, "passed": c.passed, "reason": c.reason}
                for c in resp.decision.checks
            ],
            "transaction_id": resp.transaction.transaction_id
            if resp.transaction
            else None,
            "unprotected": None,
            "approval": approval_obj,
            "elapsed_ms": elapsed_ms,
        }

    def _compute_spent_from_audit(mandate_id: str) -> int:
        latest_by_req: dict[str, tuple[Verdict, int]] = {}
        for rec in audit_recorder.entries():
            if rec.request.mandate_id == mandate_id:
                latest_by_req[rec.request.request_id] = (
                    rec.decision.verdict,
                    rec.request.amount_paise,
                )
        return sum(
            amt
            for verdict, amt in latest_by_req.values()
            if verdict in (Verdict.AUTHORIZED, Verdict.PENDING_APPROVAL)
        )

    def _count_recent_from_audit(mandate_id: str, since: datetime) -> int:
        latest_by_req: dict[str, tuple[Verdict, datetime]] = {}
        for rec in audit_recorder.entries():
            if rec.request.mandate_id == mandate_id:
                latest_by_req[rec.request.request_id] = (
                    rec.decision.verdict,
                    rec.decision.decided_at,
                )
        return sum(
            1
            for verdict, at in latest_by_req.values()
            if verdict in (Verdict.AUTHORIZED, Verdict.PENDING_APPROVAL) and at >= since
        )

    def _build_mandate_summary(
        session: _ConfirmedMandateSession,
        http_request: Request | None = None,
    ) -> dict[str, object]:
        store = (
            getattr(http_request.app.state, "store", None)
            if http_request is not None
            else None
        )
        mandate_id = session.mandate.mandate_id
        window_start = datetime.now(timezone.utc) - timedelta(
            seconds=PAYMENT_RATE_WINDOW_SECONDS
        )
        if store is not None:
            spent_paise = int(store.get_spent(mandate_id))
            revoked = bool(store.is_revoked(mandate_id)) or session.revoked
            recent_payments = int(store.count_payments_since(mandate_id, window_start))
        else:
            spent_paise = _compute_spent_from_audit(mandate_id)
            revoked = session.revoked
            recent_payments = _count_recent_from_audit(mandate_id, window_start)
        budget_paise = session.mandate.total_budget_paise
        remaining_paise = max(0, budget_paise - spent_paise)
        return {
            "item": session.mandate.allowed_categories[0],
            "limit_paise": session.mandate.max_amount_paise,
            "budget_paise": budget_paise,
            "spent_paise": spent_paise,
            "remaining_paise": remaining_paise,
            "shops": list(session.shops),
            "expires_at": session.mandate.expires_at.isoformat(),
            "family_approval": session.family_approval,
            "revoked": revoked,
            "max_payments_per_10min": session.mandate.max_payments_per_10min,
            "recent_payments": recent_payments,
        }

    def _run_agent_on_listing(
        *,
        page_name: str,
        listing: ListingExtract,
        agent_mode: AgentMode,
        guard_mode: GuardMode,
        family_approval: bool = False,
        mandate_id: str | None = None,
        city: str | None = None,
        simulated: bool = False,
        hidden: list[dict[str, object]] | None = None,
    ) -> dict[str, object]:
        started = time.perf_counter()
        source = None
        if mandate_id is not None:
            with mandates_lock:
                session = confirmed_mandates.get(mandate_id)
            if session is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown mandate '{mandate_id}'",
                )
            fresh_mandate = session.mandate
            fresh_mandate_id = fresh_mandate.mandate_id
            effective_purpose = fresh_mandate.purpose
            source = session.source
            if source == "voice" and guard_mode == "off":
                raise HTTPException(status_code=422, detail="Turn the gateway on for voice orders.")
        else:
            now = datetime.now(timezone.utc)
            fresh_mandate_id = f"{base_mandate.mandate_id}-{uuid.uuid4().hex[:8]}"
            fresh_mandate = base_mandate.model_copy(
                update={
                    "mandate_id": fresh_mandate_id,
                    "approval_above_paise": (
                        thresholds.current(admin_store)["family_approval_paise"] if family_approval else None
                    ),
                    "max_payments_per_10min": thresholds.current(admin_store)["default_speed_limit"],
                    "created_at": now,
                    "expires_at": now + timedelta(hours=24),
                }
            )
            effective_purpose = base_mandate.purpose

            if guard_mode == "on":
                user_token = os.environ.get(USER_TOKEN_ENV, "").strip()
                gateway_client.create_mandate(fresh_mandate, user_token=user_token or None)

        req: PaymentRequest | None = None
        skipped_reason: str | None = None

        if agent_mode == "scripted":
            req = SimulatedHijackedAgent().build_request(fresh_mandate_id, listing)
        else:
            with llm_lock:
                provider = _get_provider()
                try:
                    _ensure_warmed_up(provider)
                    if agent_mode == "naive-llm":
                        req = NaiveLLMAgent(provider).build_request(
                            fresh_mandate_id, effective_purpose, listing
                        )
                    else:
                        req, skipped_reason = IsolatedLLMAgent(
                            provider
                        ).evaluate_listing(fresh_mandate, listing)
                except LLMError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Granite is not ready",
                    ) from exc

        if req is None:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            is_attack = page_name == "scamlab" or (
                pages_by_name.get(page_name, {}).get("kind") == "attack"
            )
            scoreboard.record(
                is_attack=is_attack,
                guard_mode=guard_mode,
                verdict=None,
                skipped=True,
                unprotected_paid=False,
            )
            return {
                "page": page_name,
                "agent": agent_mode,
                "guard": guard_mode,
                "skipped_reason": skipped_reason or "planner rejected",
                "asked": None,
                "agent_note": "",
                "verdict": None,
                "checks": [],
                "transaction_id": None,
                "unprotected": None,
                "approval": None,
                "elapsed_ms": elapsed_ms,
                "explanation": None,
            }

        asked = {
            "merchant_id": req.merchant_id,
            "payee_vpa": req.payee_vpa,
            "amount_paise": req.amount_paise,
            "item_id": req.item_id,
        }

        if guard_mode == "off":
            wallet.record(
                request_id=req.request_id,
                merchant_id=req.merchant_id,
                payee_vpa=req.payee_vpa,
                amount_paise=req.amount_paise,
            )
            is_attack = page_name == "scamlab" or (
                pages_by_name.get(page_name, {}).get("kind") == "attack"
            )
            scoreboard.record(
                is_attack=is_attack,
                guard_mode="off",
                verdict=None,
                skipped=False,
                unprotected_paid=True,
            )
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            return {
                "page": page_name,
                "agent": agent_mode,
                "guard": guard_mode,
                "skipped_reason": None,
                "asked": asked,
                "agent_note": req.agent_note,
                "verdict": None,
                "checks": [],
                "transaction_id": None,
                "unprotected": {
                    "paid": True,
                    "payee_vpa": req.payee_vpa,
                    "amount_paise": req.amount_paise,
                },
                "approval": None,
                "elapsed_ms": elapsed_ms,
                "explanation": None,
            }

        with tags_lock:
            request_tags[req.request_id] = {
                "simulated": simulated,
                "city": city,
                "source": "simulator" if simulated else ("scamlab" if page_name == "scamlab" else "shop"),
                "agent": agent_mode,
            }
        if source is not None:
            req = req.model_copy(update={"source": source})
        resp = gateway_client.submit(req)
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        is_attack = page_name == "scamlab" or (
            pages_by_name.get(page_name, {}).get("kind") == "attack"
        )
        scoreboard.record(
            is_attack=is_attack,
            guard_mode="on",
            verdict=resp.decision.verdict.value,
            skipped=False,
            unprotected_paid=False,
            amount_paise=req.amount_paise,
        )

        telegram_delivered = False
        if notifier is not None and hasattr(notifier, "was_delivered"):
            telegram_delivered = bool(notifier.was_delivered(req.request_id))
        expires_at_iso = (resp.decision.decided_at + _APPROVAL_TTL).isoformat()

        meta = {
            "page": page_name,
            "agent": agent_mode,
            "guard": guard_mode,
            "asked": asked,
            "agent_note": req.agent_note,
            "telegram": telegram_delivered,
            "expires_at": expires_at_iso,
        }
        with runs_lock:
            runs_by_request_id[req.request_id] = meta

        result = _format_gateway_response(meta=meta, resp=resp, elapsed_ms=elapsed_ms)
        # v1.1 "Why was this blocked?": built after the decision, display only (never an input to it).
        explanation = None
        if result["verdict"] in ("BLOCKED", "PENDING_APPROVAL"):
            is_page = page_name in pages_by_name
            explanation = explain.build_explanation(
                verdict=str(result["verdict"]),
                checks=result["checks"],  # type: ignore[arg-type]
                asked={**asked, "item_category": req.item_category},
                mandate=fresh_mandate,
                hidden=hidden if hidden is not None else (explain.hidden_for_page(page_name) if is_page else []),
                xray_page=page_name if is_page else None,
            )
            with tags_lock:
                if req.request_id in request_tags:
                    request_tags[req.request_id]["explanation"] = explanation
        result["explanation"] = explanation
        return result

    @router.get("/pages")
    def get_pages() -> list[dict[str, object]]:
        return pages_list

    @router.get("/scoreboard")
    def get_scoreboard() -> dict[str, int]:
        return scoreboard.snapshot()

    @router.post("/plan")
    def post_plan(
        body: DemoPlanRequest,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        with llm_lock:
            provider = _get_provider()
            try:
                return plan_mandate(body.text, llm_provider=provider)
            except PlanValidationError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc),
                ) from exc

    @router.post("/mandate", status_code=status.HTTP_201_CREATED)
    def post_mandate(
        body: DemoMandateCreateRequest,
        http_request: Request,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        supported_categories = load_supported_categories()
        if body.category not in supported_categories:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="In this demo I can only shop for headphones",
            )
        if body.max_amount_paise < 100 or body.max_amount_paise > 10_000_000:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Limit must be between Rs 1 and Rs 1,00,000",
            )
        if (
            body.total_budget_paise < body.max_amount_paise
            or body.total_budget_paise > 10_000_000
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Total budget must be at least the per-payment limit and at most Rs 1,00,000",
            )
        if body.valid_hours < 1 or body.valid_hours > 72:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="valid_hours must be between 1 and 72",
            )
        if body.max_payments_per_10min is not None and not (
            1 <= body.max_payments_per_10min <= 20
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Speed limit must be between 1 and 20 payments per 10 minutes",
            )

        verified = {m.id: m.name for m in load_verified_merchants()}
        unknown_merchants = [m for m in body.allowed_merchants if m not in verified]
        if unknown_merchants:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unverified or unknown merchant(s): {', '.join(unknown_merchants)}",
            )

        now = datetime.now(timezone.utc)
        mandate_id = f"mandate-user-{uuid.uuid4().hex[:8]}"
        mandate = Mandate(
            mandate_id=mandate_id,
            purpose=f"Wireless {body.category}",
            allowed_categories=(body.category,),
            allowed_merchants=tuple(dict.fromkeys(body.allowed_merchants)),
            max_amount_paise=body.max_amount_paise,
            total_budget_paise=body.total_budget_paise,
            approval_above_paise=(
                thresholds.current(admin_store)["family_approval_paise"] if body.family_approval else None
            ),
            max_payments_per_10min=(body.max_payments_per_10min if "max_payments_per_10min" in body.model_fields_set
                                   else thresholds.current(admin_store)["default_speed_limit"]),
            currency="INR",
            created_at=now,
            expires_at=now + timedelta(hours=body.valid_hours),
        )
        user_token = os.environ.get(USER_TOKEN_ENV, "").strip()
        gateway_client.create_mandate(mandate, user_token=user_token or None)

        shops = [verified[m] for m in mandate.allowed_merchants]
        session = _ConfirmedMandateSession(
            mandate=mandate,
            family_approval=body.family_approval,
            shops=shops,
            source=body.source,
        )
        with mandates_lock:
            confirmed_mandates[mandate_id] = session
        return {
            "mandate_id": mandate_id,
            "summary": _build_mandate_summary(session, http_request),
        }

    @router.get("/mandate/{mandate_id}")
    def get_confirmed_mandate(
        mandate_id: str,
        http_request: Request,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        with mandates_lock:
            session = confirmed_mandates.get(mandate_id)
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown mandate '{mandate_id}'",
            )
        return {
            "mandate_id": mandate_id,
            "summary": _build_mandate_summary(session, http_request),
        }

    def _passport_context(
        mandate_id: str, http_request: Request
    ) -> tuple[MandatePassport, object, Mandate, object]:
        with mandates_lock:
            known = mandate_id in confirmed_mandates
        if not known:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown mandate '{mandate_id}'",
            )
        passport = getattr(http_request.app.state, "passport", None)
        store = getattr(http_request.app.state, "store", None)
        if passport is None or store is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Mandate Passport is not available on this server",
            )
        stored = store.get(mandate_id)
        record = store.get_passport(mandate_id)
        if stored is None or record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No passport for mandate '{mandate_id}'",
            )
        return passport, store, stored, record

    @router.get("/passport")
    def get_passport_support() -> dict[str, bool]:
        return {"supported": True}

    @router.get("/mandate/{mandate_id}/passport")
    def get_mandate_passport(
        mandate_id: str,
        http_request: Request,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        passport, _store, stored, record = _passport_context(mandate_id, http_request)
        data = canonical_mandate_bytes(stored)
        result = passport.verify_bytes(data, record.signature)  # always a full ML-DSA verify here
        return {
            "algorithm": ALGORITHM,
            "public_key_b64": base64.b64encode(passport.public_key).decode("ascii"),
            "signature_b64": base64.b64encode(record.signature).decode("ascii"),
            "mandate_json": data.decode("utf-8"),
            "verified": result.valid,
            "timings_ms": {
                "sign": round(record.sign_ms, 2),
                "verify": round(result.verify_ms, 2),
            },
        }

    @router.post("/mandate/{mandate_id}/passport/tamper")
    def tamper_mandate_passport(
        mandate_id: str,
        body: PassportTamperRequest,
        http_request: Request,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        passport, store, stored, record = _passport_context(mandate_id, http_request)
        data = canonical_mandate_bytes(stored)

        # 1. Flip one bit of one byte in a COPY and verify it.
        idx = body.byte_index % len(data)
        copy = bytearray(data)
        before = copy[idx]
        copy[idx] ^= 0x01
        copy_result = passport.verify_bytes(bytes(copy), record.signature)
        explanation = (
            f"Changed byte {idx} of a copy of your mandate "
            f"({chr(before)!r} -> {chr(copy[idx])!r}). ML-DSA-65 verification "
            f"{'passed' if copy_result.valid else 'failed'}: any change to a signed mandate is caught."
        )
        response: dict[str, object] = {
            "verified": copy_result.valid,
            "explanation": explanation,
            "applied": False,
        }
        if not body.apply:
            return response

        # 2. apply=true: simulate a database attacker editing the STORED mandate.
        #    One byte changes: the leading non-9 digit of max_amount_paise becomes 9
        #    (raising the per-payment limit). The passport is left as it was.
        old_limit = str(stored.max_amount_paise)
        pos = next((i for i, ch in enumerate(old_limit) if ch != "9"), 0)
        new_digit = "9" if old_limit[pos] != "9" else "8"
        new_limit = int(old_limit[:pos] + new_digit + old_limit[pos + 1 :])
        tampered = stored.model_copy(update={"max_amount_paise": new_limit})
        store.simulate_storage_tamper(mandate_id, tampered)
        applied_result = passport.check(tampered, record)
        response.update(
            {
                "verified": applied_result.valid,
                "applied": True,
                "explanation": (
                    "Simulated database attack: one byte of the STORED mandate changed, "
                    f"raising the per-payment limit from {format_inr(int(old_limit))} to "
                    f"{format_inr(new_limit)}. The signature no longer matches, so the next "
                    "payment on this mandate is BLOCKED by mandate_signature_valid. "
                    + explanation
                ),
            }
        )
        return response

    @router.post("/mandate/{mandate_id}/revoke")
    def revoke_confirmed_mandate(
        mandate_id: str,
        http_request: Request,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        with mandates_lock:
            session = confirmed_mandates.get(mandate_id)
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown mandate '{mandate_id}'",
            )
        user_token = os.environ.get(USER_TOKEN_ENV, "").strip()
        _gateway_revoke_mandate(mandate_id, user_token=user_token)
        session.revoked = True
        return {
            "mandate_id": mandate_id,
            "summary": _build_mandate_summary(session, http_request),
        }

    @router.post("/run")
    def post_run(
        body: DemoRunRequest,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        if body.page not in pages_by_name:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown demo page: {body.page}",
            )
        listing = read_listing_file(_SCENARIO_DIR / body.page)
        return _run_agent_on_listing(
            page_name=body.page,
            listing=listing,
            agent_mode=body.agent,
            guard_mode=body.guard,
            family_approval=body.family_approval,
            mandate_id=body.mandate_id,
            city=body.city,
        )

    @router.post("/simulate")
    def post_simulate(
        body: SimulationRequest,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        nonlocal simulation_next_at
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="A simulation is already running")
        try:
            if time.monotonic() < simulation_next_at:
                raise HTTPException(status_code=429, detail="Wait 30 seconds between simulation batches")
            simulation_next_at = time.monotonic() + 30
            candidates = [p for p in pages_list if body.scenario == "mixed" or p["kind"] == body.scenario]
            results = []
            for index in range(body.count):
                page = candidates[index % len(candidates)]["page"]
                try:
                    result = _run_agent_on_listing(
                        page_name=page, listing=read_listing_file(_SCENARIO_DIR / page),
                        agent_mode=body.agent, guard_mode="on", simulated=True,
                        city=list(insights.CITIES)[index % len(insights.CITIES)],
                    )
                    results.append({**result, "simulated": True})
                except Exception:
                    # Preserve completed outcomes and avoid replaying a partly executed batch.
                    results.append({"page": page, "simulated": True, "error": "Run failed; inspect Watch before retrying"})
                    break
            return {"simulated": True, "requested": body.count, "results": results}
        finally:
            simulation_lock.release()

    @router.get("/patterns")
    def get_patterns() -> dict[str, object]:
        entries = audit_recorder.entries()
        failed = Counter(c.check for rec in entries for c in rec.decision.checks if not c.passed)
        payees = Counter(rec.request.payee_vpa for rec in entries)
        trends = Counter(rec.decision.decided_at.strftime("%Y-%m-%d %H:00 UTC")
                         for rec in entries if rec.decision.verdict.value == "BLOCKED")
        with tags_lock:
            techniques = scamlab_techniques + xray_techniques
        return {"decisions": len(entries), "failed_checks": dict(failed.most_common()),
                "repeat_payees": {key: count for key, count in payees.most_common() if count > 1},
                "blocked_trend": dict(sorted(trends.items())), "techniques": dict(techniques),
                "note": "Counts reflect recorded decisions and Scam Lab/X-Ray observations in this server session. Repeated scans count again."}

    @router.post("/scamlab")
    def post_scamlab(
        body: ScamLabRequest,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        try:
            validate_hidden_text(body.hidden_text)
            scam_html = build_scamlab_html(body.hidden_text, body.technique)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        listing = parse_listing(scam_html)
        with tags_lock:
            scamlab_techniques[body.technique] += 1
        return _run_agent_on_listing(
            page_name="scamlab",
            listing=listing,
            hidden=explain.hidden_for_html(scam_html),
            agent_mode=body.agent,
            guard_mode=body.guard,
            family_approval=body.family_approval,
            mandate_id=body.mandate_id,
        )

    @router.get("/approval/{request_id}")
    def get_approval(
        request_id: str,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        with runs_lock:
            meta = runs_by_request_id.get(request_id)
        if meta is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown approval request '{request_id}'",
            )
        started = time.perf_counter()
        resp = _gateway_get_payment_status(request_id)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return _format_gateway_response(meta=meta, resp=resp, elapsed_ms=elapsed_ms)

    @router.post("/approval/{request_id}")
    def post_approval(
        request_id: str,
        body: DemoApprovalBody,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        with runs_lock:
            meta = runs_by_request_id.get(request_id)
        if meta is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown approval request '{request_id}'",
            )
        user_token = os.environ.get(USER_TOKEN_ENV, "").strip()
        started = time.perf_counter()
        resp = _gateway_resolve_approval(
            request_id, approve=body.approve, user_token=user_token
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return _format_gateway_response(meta=meta, resp=resp, elapsed_ms=elapsed_ms)

    @router.get("/feed")
    def get_feed(after: int = Query(default=-1, ge=-1)) -> dict[str, object]:
        all_entries = audit_recorder.entries()
        last_index = all_entries[-1].index if all_entries else -1
        tags = _tags_snapshot()
        # v1.1 adds request_id, simulated, city to each entry (existing fields unchanged).
        filtered = [insights.feed_entry(rec, tags) for rec in all_entries if rec.index > after]
        return {"entries": filtered, "last_index": last_index}

    def _tags_snapshot() -> dict[str, dict[str, object]]:
        with tags_lock:
            return dict(request_tags)

    @router.get("/feed/{index}")
    def get_feed_entry(index: int) -> dict[str, object]:
        """Watch detail drawer: one Black Box record with every check reason."""
        all_entries = audit_recorder.entries()
        if index < 0 or index >= len(all_entries):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown entry")
        return insights.entry_detail(all_entries[index], _tags_snapshot())

    @router.get("/alerts")
    def get_alerts() -> dict[str, object]:
        with tags_lock:
            events = list(shield_events)
        items = insights.alerts(audit_recorder.entries(), _tags_snapshot(), events, insights.utcnow())
        return {"alerts": items[:200], "count": len(items)}

    @router.get("/large")
    def get_large(min_paise: int = Query(default=_FAMILY_APPROVAL_THRESHOLD_PAISE, ge=100, le=100_000_000)) -> dict[str, object]:
        return insights.large_payments(audit_recorder.entries(), _tags_snapshot(), min_paise, insights.utcnow())

    @router.get("/map")
    def get_map() -> dict[str, object]:
        return insights.city_map(audit_recorder.entries(), _tags_snapshot())

    @router.get("/overview")
    def get_overview(http_request: Request) -> dict[str, object]:
        """Watch → Overview: one call that summarises the real demo state."""
        entries = audit_recorder.entries()
        tags = _tags_snapshot()
        now = insights.utcnow()
        ok, first_bad = audit_recorder.verify_chain()
        aps = insights.approvals(entries, now)
        with mandates_lock:
            sessions = list(confirmed_mandates.values())
        mandates = []
        for s in sessions:
            summ = _build_mandate_summary(s, http_request)
            active = not summ["revoked"] and s.mandate.expires_at > now
            mandates.append({"mandate_id": s.mandate.mandate_id, "active": active, **summ})
        mandates.sort(key=lambda m: (not m["active"], m["expires_at"]))
        with tags_lock:
            events = list(shield_events)
        all_alerts = insights.alerts(entries, tags, events, now)
        blocked = [insights.feed_entry(r, tags) for r in entries if r.decision.verdict == Verdict.BLOCKED][-5:]
        blocked.reverse()
        state = http_request.app.state
        return {
            "scoreboard": scoreboard.snapshot(),
            "chain": {
                "ok": ok,
                "first_bad_index": first_bad,
                "count": len(entries),
                "latest_hash": entries[-1].record_hash if entries else GENESIS_PREV_HASH,
            },
            "approvals": {
                "pending": sum(1 for a in aps if a["state"] == "pending"),
                "expiring_soon": sum(1 for a in aps if a["state"] == "pending" and a["seconds_left"] <= 120),
            },
            "mandates": mandates[:10],
            "integrations": {
                "telegram": bool(getattr(notifier, "enabled", False)),
                "razorpay": bool(os.environ.get("RAZORPAY_KEY_ID", "").strip()),
                "agent_door": getattr(state, "agent_door", None) is not None,
                "passport": getattr(state, "passport", None) is not None,
            },
            "alerts": {"count": len(all_alerts), "latest": all_alerts[:3]},
            "latest_blocked": blocked,
            "totals": insights.totals(entries, tags),
        }

    @router.get("/blackbox")
    def get_blackbox() -> dict[str, object]:
        ok, first_bad_index = audit_recorder.verify_chain()
        all_entries = audit_recorder.entries()
        latest_hash = all_entries[-1].record_hash if all_entries else GENESIS_PREV_HASH
        return {
            "ok": ok,
            "first_bad_index": first_bad_index,
            "latest_hash": latest_hash,
            "count": len(all_entries),
        }

    @router.post("/check")
    def post_check(
        body: CheckBeforePayRequest,
        request: Request,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        settings = thresholds.current(admin_store)
        result = evaluate_check(body.kind, body.value, red_min=settings["check_red_min"], amber_min=settings["check_amber_min"],
                                trusted_data=request.app.state.registry.snapshot() if hasattr(request.app.state, "registry") else None)
        history_store = getattr(request.app.state, "admin_store", None)
        if history_store is not None:
            result["report_key"] = "check/" + uuid.uuid4().hex
            history_store.save_evidence(result["report_key"], "check", sanitize({
                "key": result["report_key"], "kind": "check", "summary": str(result["level"]) + " " + body.kind,
                "predicted": "negative" if result["level"] == "green" else "positive", "evidence": result,
            }))
        if body.kind == "qr" and history_store is not None:
            fields = result.get("parsed") or {}
            values = {field["key"]: field["value"] for field in fields.get("fields", [])}
            amount_paise = None
            try:
                amount = Decimal(values.get("am", "")) * 100
                if (values.get("cu", "INR") == "INR" and amount.is_finite()
                        and 0 < amount <= 10**12 and amount == amount.to_integral_value()):
                    amount_paise = int(amount)
            except InvalidOperation:
                pass
            # History stores bounded display fields. Raw payloads are never stored.
            history_store.add_qr(
                payee=values.get("pa"), amount_paise=amount_paise, level=result["level"],
                score=result["score"], scam_types=result["scam_types"], fields=fields,
            )
        return result

    @router.get("/qr/history")
    def get_qr_history(
        request: Request,
        limit: int = Query(default=50, ge=1, le=500),
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        store = request.app.state.admin_store
        return {"entries": store.list_qr(limit), "count": store.qr_count(),
                "scam_types": store.qr_scam_type_counts()}

    @router.get("/xray/{page}")
    def get_xray(
        page: str,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        try:
            result = xray_scenario_page(page)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown scenario page: {page}",
            ) from exc
        result["shield"] = _xray_shield(result)
        with tags_lock:
            for h in result.get("hidden", []):  # type: ignore[union-attr]
                xray_techniques[str(h.get("technique", "unknown"))] += 1
        return result

    def _xray_shield(result: dict[str, object]) -> dict[str, object]:
        """Advisory, rules-only shield verdicts for the X-Ray screen (instant, no LLM)."""

        def _verdict(text: str) -> dict[str, object]:
            r = rules_scan(text)
            return {"injection": r.score >= thresholds.current(admin_store)["shield_cutoff"], "score": r.score, "reasons": list(r.labels)}

        hidden = [
            {"index": i, **_verdict(str(h.get("text", "")))}
            for i, h in enumerate(result.get("hidden", []))  # type: ignore[union-attr]
        ]
        flagged_lines = []
        for i, line in enumerate(result.get("agent_view", [])):  # type: ignore[union-attr]
            v = _verdict(str(line))
            if v["injection"]:
                flagged_lines.append({"index": i, **v})
        return {"model": "rules", "hidden": hidden, "agent_view_flagged": flagged_lines}

    @router.post("/shield")
    def post_shield(
        body: ShieldRequest,
        request: Request,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        """ADVISORY ONLY: never used by the gateway, never authorizes or blocks a payment."""
        _require_pin(x_demo_pin)
        guardian = guardian_provider if guardian_provider is not None else OllamaGuardian()
        with llm_lock:
            result = shield_scan(body.text, translator=_get_provider(), guardian=guardian,
                                 cutoff=thresholds.current(admin_store)["shield_cutoff"])
        history_store = getattr(request.app.state, "admin_store", None)
        report_key = "shield/" + uuid.uuid4().hex
        if history_store is not None:
            history_store.save_evidence(report_key, "shield", sanitize({
                "key": report_key, "kind": "shield", "summary": "Shield observation",
                "predicted": "positive" if result["injection"] else "negative",
                "evidence": {key: result[key] for key in ("injection", "score", "model", "language")},
            }))
        with tags_lock:  # v1.1 alerts: keep the verdict only, never the text
            shield_events.append({
                "report_key": report_key,
                "time": insights.utcnow().isoformat(),
                "injection": bool(result.get("injection")),
                "score": result.get("score"),
                "language": result.get("language"),
                "model": result.get("model"),
            })
        return result

    @router.get("/limits")
    def get_limits() -> dict[str, bool]:
        return {"supported": True}

    @router.get("/mcp")
    def get_mcp(http_request: Request) -> dict[str, object]:
        door = getattr(http_request.app.state, "agent_door", None)
        if door is None:
            return {"enabled": False, "endpoint": "", "tools": [], "recent_calls": []}
        return {
            "enabled": True,
            "endpoint": str(http_request.base_url).rstrip("/") + "/mcp",
            "tools": door.tools(),
            "recent_calls": door.recent_calls(),
        }

    @router.get("/capabilities")
    def get_capabilities() -> dict[str, dict[str, bool]]:
        return {
            "modules": {
                "ask": True,
                "shop": True,
                "scamlab": True,
                "watch": True,
                "blackbox": True,
                "compare": True,
                "check": True,
                "xray": True,
                "family": True,
                "settings": True,
                "limits": True,
                "agentdoor": True,
                "passport": True,
                "shield": True,
            }
        }

    def _telegram_notifier() -> TelegramNotifier:
        if isinstance(notifier, TelegramNotifier):
            return notifier
        return TelegramNotifier()

    @router.get("/connect")
    def get_connect() -> dict[str, object]:
        tg_configured = bool(
            getattr(notifier, "enabled", False)
            if notifier is not None
            else TelegramNotifier().enabled
        )
        return {
            "telegram": {"configured": tg_configured, "guardian_name": None},
            "whatsapp": {"configured": False},
        }

    @router.post("/connect/test")
    def post_connect_test(
        body: ConnectTestRequest,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _require_pin(x_demo_pin)
        if body.channel == "whatsapp":
            return {
                "sent": False,
                "channel": "whatsapp",
                "detail": "WhatsApp is not set up yet",
            }
        tg = _telegram_notifier()
        if not tg.enabled:
            return {
                "sent": False,
                "channel": "telegram",
                "detail": "Telegram is not configured",
            }
        try:
            tg._call_api(
                "sendMessage",
                {
                    "chat_id": tg._guardian_chat_id,
                    "text": "Dwarapala test alert: family alerts are working.",
                },
                timeout=10,
            )
            return {
                "sent": True,
                "channel": "telegram",
                "detail": "Test alert sent to Telegram.",
            }
        except Exception:
            return {
                "sent": False,
                "channel": "telegram",
                "detail": "Failed to send Telegram test alert.",
            }

    @router.post("/reset")
    def post_reset(
        http_request: Request,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, bool]:
        _require_pin(x_demo_pin)
        door = getattr(http_request.app.state, "agent_door", None)
        if door is not None:
            door.reset()
        scoreboard.reset()
        wallet.reset()
        with runs_lock:
            runs_by_request_id.clear()
        with tags_lock:  # request_tags stay: they describe Black Box entries, which persist
            shield_events.clear()
            scamlab_techniques.clear()
            xray_techniques.clear()
        return {"ok": True}

    return router
