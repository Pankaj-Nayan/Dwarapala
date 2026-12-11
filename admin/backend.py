"""Authenticated administration APIs using the existing store and audit guards."""
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import Field, field_validator

from admin import analysis
from admin import thresholds
from admin import trusted
from admin.auth import ADMIN_TOKEN_HEADER, make_admin_guard
from admin.router import AdminWrite, audit_fields, _no_control
from admin.sanitize import sanitize


class ReportWrite(AdminWrite):
    report_key: str = Field(min_length=1, max_length=200)


class CaseCreate(ReportWrite):
    title: str = Field(min_length=1, max_length=160)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value):
        value = _no_control(value)
        if not value:
            raise ValueError("Title must not be blank")
        return value


class CaseState(AdminWrite):
    status: Literal["open", "investigating", "resolved", "dismissed"]


class CaseNote(AdminWrite):
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text")
    @classmethod
    def clean_text(cls, value):
        value = _no_control(value)
        if not value:
            raise ValueError("Note must not be blank")
        return value


class LabelWrite(ReportWrite):
    label: Literal["correct", "false_positive", "false_negative"]


class ThresholdWrite(AdminWrite):
    changes: dict = Field(min_length=1, max_length=5)


class RollbackWrite(AdminWrite):
    audit_index: int = Field(ge=0, strict=True)


class FlaggedWrite(AdminWrite):
    vpa: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._-]+@[A-Za-z0-9.-]+$")
    operation: Literal["add", "remove"]


class CatalogWrite(AdminWrite):
    merchant_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    item_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    price_paise: int | None = Field(default=None, gt=0, le=10**12, strict=True)
    operation: Literal["add", "remove"]


def create_backend_router(app, token):
    store = app.state.admin_store
    guard = make_admin_guard(token)

    def authorized(request: Request, value: str | None = Header(default=None, alias=ADMIN_TOKEN_HEADER)):
        guard(value)
        if request.method != "GET" and not store.verify_audit()[0]:
            raise HTTPException(409, "Administrative audit integrity check failed")

    router = APIRouter(dependencies=[Depends(authorized)])

    def registry_snapshot():
        try:
            return trusted.build(store)
        except (OSError, ValueError) as error:
            raise HTTPException(503, "Trusted data could not be loaded; no changes applied") from error

    def audit(body, action, target, before, after):
        return sanitize(audit_fields(body, action=action, target=target, before=before, after=after))

    def case(case_id):
        result = store.get_case(case_id)
        if result is None:
            raise HTTPException(404, "Case not found")
        return result

    def report(body):
        duplicate = store.case_for_report(body.report_key)
        if duplicate:
            raise HTTPException(409, {"message": "Report already associated", "case_id": duplicate})
        result = analysis.resolve(app, body.report_key)
        if result["predicted"] == "negative":
            raise HTTPException(422, "Cases require a flagged observation or alert")
        duplicate = store.case_for_report(result["key"])
        if duplicate:
            raise HTTPException(409, {"message": "Report already associated", "case_id": duplicate})
        return result

    @router.get("/reports")
    def get_reports() -> dict:
        return {"reports": sanitize(analysis.sources(app))}

    @router.get("/cases")
    def get_cases() -> dict:
        return {"cases": store.list_cases()}

    @router.get("/cases/{case_id}")
    def get_case(case_id: str) -> dict:
        return case(case_id)

    @router.post("/cases", status_code=201)
    def create_case(body: CaseCreate) -> dict:
        with store.atomic():
            evidence = report(body)
            store.save_evidence(evidence["key"], evidence["kind"], evidence)
            case_id = store.create_case(title=sanitize(body.title), report=evidence,
                audit=audit(body, "case.create", "cases", None, None))
            return case(case_id)

    @router.post("/cases/{case_id}/reports")
    def add_report(case_id: str, body: ReportWrite) -> dict:
        with store.atomic():
            previous = case(case_id)
            evidence = report(body)
            store.save_evidence(evidence["key"], evidence["kind"], evidence)
            store.add_report(case_id, evidence, audit=audit(body, "case.report", f"cases/{case_id}", previous["reports"], evidence))
            return case(case_id)

    @router.post("/cases/{case_id}/status")
    def set_status(case_id: str, body: CaseState) -> dict:
        with store.atomic():
            previous = case(case_id)
            store.set_case_status(case_id, body.status, audit=audit(body, "case.status", f"cases/{case_id}", previous["status"], body.status))
            return case(case_id)

    @router.post("/cases/{case_id}/notes")
    def add_note(case_id: str, body: CaseNote) -> dict:
        with store.atomic():
            previous = case(case_id)
            store.add_note(case_id, sanitize(body.actor), sanitize(body.text),
                audit=audit(body, "case.note", f"cases/{case_id}", previous["notes"], sanitize(body.text)))
            return case(case_id)

    @router.post("/labels")
    def set_label(body: LabelWrite) -> dict:
        with store.atomic():
            evidence = analysis.resolve(app, body.report_key)
            predicted = evidence["predicted"]
            if predicted == "pending" or (body.label == "false_positive" and predicted != "positive") or (body.label == "false_negative" and predicted != "negative"):
                raise HTTPException(422, "Label contradicts the recorded prediction")
            previous = store.get_label(evidence["kind"], evidence["key"])
            store.save_evidence(evidence["key"], evidence["kind"], evidence)
            store.set_label(target_kind=evidence["kind"], target_key=evidence["key"], label=body.label,
                predicted=predicted, note=sanitize(body.reason),
                audit=audit(body, "label.set", "labels/" + evidence["key"], previous, body.label))
            return {"label": store.get_label(evidence["kind"], evidence["key"])}

    @router.get("/learning")
    def get_learning() -> dict:
        labels = store.list_labels()
        return {"labels": labels, **analysis.metrics(labels), "models": app.state.health.snapshot(app)["models"]}

    @router.get("/thresholds")
    def get_thresholds() -> dict:
        return {"values": thresholds.current(store), "bounds": thresholds.BOUNDS,
                "history": store.list_audit("thresholds", limit=-1)}

    @router.get("/thresholds/suggestions")
    def suggestions() -> dict:
        old = thresholds.current(store)
        changes = {"check_red_min": max(40, old["check_red_min"] - 5),
                   "check_amber_min": max(10, min(old["check_amber_min"] - 5, max(40, old["check_red_min"] - 5) - 1)),
                   "shield_cutoff": max(0.2, round(old["shield_cutoff"] - 0.05, 2)),
                   "family_approval_paise": max(50000, old["family_approval_paise"] - 50000),
                   "default_speed_limit": max(1, (old["default_speed_limit"] or 6) - 1)}
        suggested = thresholds.validate(old, changes)
        return {"current": old, "suggested": suggested, "applied": False,
                "basis": "Bounded tightening options; no automatic learning or application"}

    def apply_thresholds(body, changes, action):
        old = thresholds.current(store)
        try:
            new = thresholds.validate(old, changes)
        except (ValueError, TypeError, OverflowError) as error:
            raise HTTPException(422, str(error)) from error
        record = store.set_setting(thresholds.SETTING_KEY, new,
            audit=audit(body, action, "thresholds", old, new))
        return {"values": new, "audit_index": record["idx"], "loosened": thresholds.loosened_keys(old, new)}

    @router.post("/thresholds")
    def update_thresholds(body: ThresholdWrite) -> dict:
        with store.atomic():
            return apply_thresholds(body, body.changes, "thresholds.update")

    @router.post("/thresholds/rollback")
    def rollback_thresholds(body: RollbackWrite) -> dict:
        with store.atomic():
            entry = store.get_audit(body.audit_index)
            if entry is None or entry["target"] != "thresholds":
                raise HTTPException(404, "Threshold revision not found")
            if thresholds.current(store) != entry["after"]:
                raise HTTPException(409, "Thresholds changed since that revision")
            return apply_thresholds(body, entry["before"], "thresholds.rollback")

    @router.get("/trusted")
    def get_trusted() -> dict:
        with store.atomic():
            return {**registry_snapshot().snapshot(), "checks": trusted.rules(),
                    "history": store.list_audit("trusted/", limit=-1)}

    @router.post("/trusted/flagged")
    def set_flagged(body: FlaggedWrite) -> dict:
        with store.locked():
            with store.atomic():
                before = registry_snapshot().snapshot()
                vpa = body.vpa.lower()
                store.set_flagged_op(vpa, body.operation,
                    audit=audit(body, "trusted.flagged", "trusted/flagged/" + vpa,
                                vpa in before["flagged_vpas"], body.operation == "add"))
                candidate = registry_snapshot()
            app.state.registry = candidate
            return {"flagged_vpas": candidate.snapshot()["flagged_vpas"]}

    @router.post("/trusted/catalog")
    def set_catalog(body: CatalogWrite) -> dict:
        with store.locked():
            with store.atomic():
                before = registry_snapshot().snapshot()
                if body.merchant_id not in {row["merchant_id"] for row in before["merchants"]}:
                    raise HTTPException(422, "Unknown merchant")
                if body.operation == "add" and body.price_paise is None:
                    raise HTTPException(422, "Adding an entry requires positive integer paise")
                if body.operation == "remove" and body.price_paise is not None:
                    raise HTTPException(422, "Removing an entry must omit price_paise")
                price = body.price_paise if body.operation == "add" else None
                store.set_catalog_entry(body.merchant_id, body.item_id, price,
                    audit=audit(body, "trusted.catalog", f"trusted/catalog/{body.merchant_id}/{body.item_id}",
                                before["catalog"].get(body.merchant_id, {}).get(body.item_id), price))
                candidate = registry_snapshot()
            app.state.registry = candidate
            return {"catalog": candidate.snapshot()["catalog"]}

    @router.get("/system-status")
    def system_status() -> dict:
        return app.state.health.snapshot(app)

    @router.get("/export")
    def export() -> dict:
        with store.atomic():
            data = store.export()
            return sanitize({key: data[key] for key in ("exported_at", "cases", "labels", "admin_audit", "admin_audit_verify")})

    @router.post("/reset")
    def reset(body: AdminWrite) -> dict:
        with store.atomic():
            before = {"cases": len(store.list_cases()), "labels": len(store.list_labels()),
                      "qr_history": store.qr_count(), "evidence": len(store.list_evidence())}
            record = store.reset_admin_data(preserve_configuration=True,
                audit=audit(body, "admin.reset", "admin-data", before, dict.fromkeys(before, 0)))
            return {"reset": list(before), "audit_index": record["idx"],
                    "preserved": ["admin audit", "thresholds", "trusted overlays", "Black Box", "mandates", "payment state"]}

    return router
