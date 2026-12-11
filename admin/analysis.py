"""Case evidence and analyst metrics derived from stored observations."""
from collections import Counter

from fastapi import HTTPException

from admin.sanitize import sanitize
from payment_sandbox.sandbox import list_transactions


def decision_evidence(app, record):
    transaction = next((tx.transaction_id for tx in list_transactions()
                        if tx.request_id == record.request.request_id), None)
    verdict = record.decision.verdict.value
    return {
        "key": "decision/" + record.record_hash, "kind": "decision",
        "summary": verdict + " · " + record.request.payee_vpa,
        "predicted": "positive" if verdict == "BLOCKED" else ("negative" if verdict == "AUTHORIZED" else "pending"),
        "evidence": {"audit_index": record.index, "record_hash": record.record_hash,
                     "transaction_id": transaction, "request_id": record.request.request_id,
                     "decision": record.decision.model_dump(mode="json", exclude={"authorization_token"}),
                     "request": record.request.model_dump(mode="json")},
    }


def sources(app):
    store = app.state.admin_store
    current = [decision_evidence(app, rec) for rec in app.state.audit.entries()]
    # QR records created before generic evidence capture remain addressable.
    for qr in store.list_qr(500):
        current.append({"key": f"qr/{qr['id']}/{qr['at']}", "kind": "qr",
                        "summary": qr["level"] + " QR check", "predicted": "negative" if qr["level"] == "green" else "positive",
                        "evidence": qr})
    return list({item["key"]: item for item in current + store.list_evidence()}.values())


def resolve(app, key):
    evidence = next((item for item in sources(app) if item["key"] == key), None)
    if evidence is None:
        raise HTTPException(404, "Evidence reference not found")
    return sanitize(evidence)


def metrics(labels):
    counts = Counter(tp=0, tn=0, fp=0, fn=0)
    for item in labels:
        if item["label"] == "false_positive":
            counts["fp"] += 1
        elif item["label"] == "false_negative":
            counts["fn"] += 1
        elif item["predicted"] == "positive":
            counts["tp"] += 1
        else:
            counts["tn"] += 1
    precision_n = counts["tp"] + counts["fp"]
    recall_n = counts["tp"] + counts["fn"]
    return {"counts": dict(counts), "label_count": len(labels),
            "precision": {"value": counts["tp"] / precision_n if precision_n else None, "label_count": precision_n},
            "recall": {"value": counts["tp"] / recall_n if recall_n else None, "label_count": recall_n},
            "retraining": False, "scope": "Analyst-labelled observations only"}
