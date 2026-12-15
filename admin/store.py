"""Persistent admin data (standard-library sqlite3).

Holds: the append-only, hash-chained admin audit log; demo-side tunable
settings; the trusted-list overlay (flagged VPAs, catalogue prices); Check
Before Pay QR history; cases with their reports and notes; analyst labels.

The file lives in DWARAPALA_DATA_DIR (default ``data/``, git-ignored). Tests
pass ``":memory:"``. Gateway decisions have a separate append-only chain.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any

DATA_DIR_ENV = "DWARAPALA_DATA_DIR"
DB_FILENAME = "dwarapala_admin.sqlite3"
GENESIS = "0" * 64

CASE_STATUSES = ("open", "investigating", "resolved", "dismissed")
LABELS = ("correct", "false_positive", "false_negative")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_audit (
    idx INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    before_json TEXT NOT NULL,
    after_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    highlight INTEGER NOT NULL DEFAULT 0,
    prev_hash TEXT NOT NULL,
    record_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gateway_audit (idx INTEGER PRIMARY KEY, record_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS flagged_overlay (vpa TEXT PRIMARY KEY, op TEXT NOT NULL CHECK (op IN ('add','remove')));
CREATE TABLE IF NOT EXISTS catalog_overlay (
    merchant_id TEXT NOT NULL, item_id TEXT NOT NULL, price_paise INTEGER,
    PRIMARY KEY (merchant_id, item_id)
);
CREATE TABLE IF NOT EXISTS qr_history (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, payee TEXT, amount_paise INTEGER,
    level TEXT NOT NULL, score INTEGER NOT NULL, scam_types_json TEXT NOT NULL, fields_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS case_reports (
    report_key TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
    kind TEXT NOT NULL, summary TEXT NOT NULL, evidence_json TEXT NOT NULL, added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS case_notes (
    id INTEGER PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id), at TEXT NOT NULL,
    actor TEXT NOT NULL, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS labels (
    target_kind TEXT NOT NULL, target_key TEXT NOT NULL, label TEXT NOT NULL,
    predicted TEXT NOT NULL, at TEXT NOT NULL, note TEXT NOT NULL,
    PRIMARY KEY (target_kind, target_key)
);
CREATE TABLE IF NOT EXISTS evidence (
    key TEXT PRIMARY KEY, kind TEXT NOT NULL, payload_json TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _record_hash(prev_hash: str, fields: dict[str, Any]) -> str:
    return hashlib.sha256((prev_hash + _canonical(fields)).encode("utf-8")).hexdigest()


def default_db_path() -> str:
    data_dir = Path(os.environ.get(DATA_DIR_ENV, "").strip() or Path(__file__).resolve().parents[1] / "data")
    data_dir.mkdir(parents=True, exist_ok=True)
    return str(data_dir / DB_FILENAME)


class AdminStore:
    """Thread-safe sqlite-backed admin data with a hash-chained audit log."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path or default_db_path()
        self._lock = RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def locked(self) -> Iterator[None]:
        with self._lock:
            yield

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            if self._conn.in_transaction:
                yield self._conn
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    @contextmanager
    def atomic(self) -> Iterator[None]:
        """Serialize a read/validate/write operation, including its audit entry."""
        with self._tx():
            yield

    def save_evidence(self, key: str, kind: str, payload: dict[str, Any]) -> None:
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO evidence VALUES (?, ?, ?)", (key, kind, _canonical(payload)))

    def evidence(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT payload_json FROM evidence WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def list_evidence(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT payload_json FROM evidence ORDER BY rowid DESC").fetchall()
        return [json.loads(row[0]) for row in rows]

    def gateway_audit_records(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute("SELECT record_json FROM gateway_audit ORDER BY idx").fetchall()
        return [row[0] for row in rows]

    def append_gateway_audit(self, index: int, record_json: str) -> None:
        with self._tx() as conn:
            conn.execute("INSERT INTO gateway_audit VALUES (?, ?)", (index, record_json))

    # ---------- admin audit (append-only, hash-chained) ----------

    def _append_audit(
        self,
        conn: sqlite3.Connection,
        *,
        actor: str,
        action: str,
        target: str,
        before: Any,
        after: Any,
        reason: str,
        highlight: bool = False,
    ) -> dict[str, Any]:
        last = conn.execute("SELECT idx, record_hash FROM admin_audit ORDER BY idx DESC LIMIT 1").fetchone()
        idx = (last["idx"] + 1) if last else 0
        prev_hash = last["record_hash"] if last else GENESIS
        fields = {
            "idx": idx,
            "at": _now(),
            "actor": actor,
            "action": action,
            "target": target,
            "before": before,
            "after": after,
            "reason": reason,
            "highlight": bool(highlight),
        }
        record_hash = _record_hash(prev_hash, fields)
        conn.execute(
            "INSERT INTO admin_audit VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                idx, fields["at"], actor, action, target, _canonical(before), _canonical(after),
                reason, int(highlight), prev_hash, record_hash,
            ),
        )
        return {**fields, "prev_hash": prev_hash, "record_hash": record_hash}

    def record(self, **kwargs: Any) -> dict[str, Any]:
        """Append one audit record on its own (for actions with no other write)."""
        with self._tx() as conn:
            return self._append_audit(conn, **kwargs)

    @staticmethod
    def _audit_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "idx": row["idx"],
            "at": row["at"],
            "actor": row["actor"],
            "action": row["action"],
            "target": row["target"],
            "before": json.loads(row["before_json"]),
            "after": json.loads(row["after_json"]),
            "reason": row["reason"],
            "highlight": bool(row["highlight"]),
            "prev_hash": row["prev_hash"],
            "record_hash": row["record_hash"],
        }

    def list_audit(self, target_prefix: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            if target_prefix:
                rows = self._conn.execute(
                    "SELECT * FROM admin_audit WHERE target LIKE ? ORDER BY idx DESC LIMIT ?",
                    (target_prefix.replace("%", "") + "%", limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM admin_audit ORDER BY idx DESC LIMIT ?", (limit,)
                ).fetchall()
        return [self._audit_row(r) for r in rows]

    def get_audit(self, idx: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM admin_audit WHERE idx = ?", (idx,)).fetchone()
        return self._audit_row(row) if row else None

    def verify_audit(self) -> tuple[bool, int | None, int]:
        """Recompute the chain. Returns (ok, first_bad_idx, count)."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM admin_audit ORDER BY idx").fetchall()
        prev = GENESIS
        for expected_idx, row in enumerate(rows):
            rec = self._audit_row(row)
            fields = {k: rec[k] for k in ("idx", "at", "actor", "action", "target", "before", "after", "reason", "highlight")}
            if rec["idx"] != expected_idx or rec["prev_hash"] != prev or _record_hash(prev, fields) != rec["record_hash"]:
                return False, rec["idx"], len(rows)
            prev = rec["record_hash"]
        return True, None, len(rows)

    def latest_audit_hash(self) -> str:
        with self._lock:
            row = self._conn.execute("SELECT record_hash FROM admin_audit ORDER BY idx DESC LIMIT 1").fetchone()
        return row["record_hash"] if row else GENESIS

    # ---------- settings ----------

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value_json"]) if row else default

    def set_setting(self, key: str, value: Any, *, audit: dict[str, Any]) -> dict[str, Any]:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO settings(key, value_json) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                (key, _canonical(value)),
            )
            return self._append_audit(conn, **audit)

    # ---------- trusted-list overlay ----------

    def flagged_overlay(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT vpa, op FROM flagged_overlay ORDER BY vpa").fetchall()
        return {r["vpa"]: r["op"] for r in rows}

    def set_flagged_op(self, vpa: str, op: str | None, *, audit: dict[str, Any]) -> dict[str, Any]:
        with self._tx() as conn:
            if op is None:
                conn.execute("DELETE FROM flagged_overlay WHERE vpa = ?", (vpa,))
            else:
                conn.execute(
                    "INSERT INTO flagged_overlay(vpa, op) VALUES (?, ?) "
                    "ON CONFLICT(vpa) DO UPDATE SET op = excluded.op",
                    (vpa, op),
                )
            return self._append_audit(conn, **audit)

    def catalog_overlay(self) -> dict[tuple[str, str], int | None]:
        with self._lock:
            rows = self._conn.execute("SELECT merchant_id, item_id, price_paise FROM catalog_overlay").fetchall()
        return {(r["merchant_id"], r["item_id"]): r["price_paise"] for r in rows}

    def set_catalog_entry(
        self, merchant_id: str, item_id: str, price_paise: int | None, *, audit: dict[str, Any]
    ) -> dict[str, Any]:
        """price_paise None marks the item removed from the catalogue."""
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO catalog_overlay(merchant_id, item_id, price_paise) VALUES (?, ?, ?) "
                "ON CONFLICT(merchant_id, item_id) DO UPDATE SET price_paise = excluded.price_paise",
                (merchant_id, item_id, price_paise),
            )
            return self._append_audit(conn, **audit)

    # ---------- QR history ----------

    def add_qr(self, *, payee: str | None, amount_paise: int | None, level: str, score: int,
               scam_types: list[str], fields: dict[str, Any]) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO qr_history(at, payee, amount_paise, level, score, scam_types_json, fields_json) "
                "VALUES (?,?,?,?,?,?,?)",
                (_now(), payee, amount_paise, level, score, _canonical(scam_types), _canonical(fields)),
            )
            # Keep the newest 500 only.
            conn.execute("DELETE FROM qr_history WHERE id NOT IN (SELECT id FROM qr_history ORDER BY id DESC LIMIT 500)")

    def list_qr(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM qr_history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [
            {
                "id": r["id"], "at": r["at"], "payee": r["payee"], "amount_paise": r["amount_paise"],
                "level": r["level"], "score": r["score"], "scam_types": json.loads(r["scam_types_json"]),
                "fields": json.loads(r["fields_json"]),
            }
            for r in rows
        ]

    def qr_scam_type_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        with self._lock:
            rows = self._conn.execute("SELECT scam_types_json FROM qr_history").fetchall()
        for r in rows:
            for t in json.loads(r["scam_types_json"]):
                counts[t] = counts.get(t, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    def qr_count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) AS n FROM qr_history").fetchone()["n"])

    # ---------- cases ----------

    def case_for_report(self, report_key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT case_id FROM case_reports WHERE report_key = ?", (report_key,)).fetchone()
        return row["case_id"] if row else None

    def create_case(self, *, title: str, report: dict[str, Any] | None, audit: dict[str, Any]) -> str:
        case_id = "case-" + uuid.uuid4().hex[:8]
        now = _now()
        with self._tx() as conn:
            conn.execute("INSERT INTO cases VALUES (?,?,?,?,?)", (case_id, title, "open", now, now))
            if report is not None:
                self._insert_report(conn, case_id, report)
            self._append_audit(conn, **{**audit, "target": f"cases/{case_id}", "after": {"title": title, "status": "open", "report": report}})
        return case_id

    @staticmethod
    def _insert_report(conn: sqlite3.Connection, case_id: str, report: dict[str, Any]) -> None:
        conn.execute(
            "INSERT INTO case_reports VALUES (?,?,?,?,?,?)",
            (report["key"], case_id, report["kind"], report["summary"], _canonical(report["evidence"]), _now()),
        )
        conn.execute("UPDATE cases SET updated_at = ? WHERE id = ?", (_now(), case_id))

    def add_report(self, case_id: str, report: dict[str, Any], *, audit: dict[str, Any]) -> None:
        with self._tx() as conn:
            self._insert_report(conn, case_id, report)
            self._append_audit(conn, **audit)

    def set_case_status(self, case_id: str, new_status: str, *, audit: dict[str, Any]) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE cases SET status = ?, updated_at = ? WHERE id = ?", (new_status, _now(), case_id))
            self._append_audit(conn, **audit)

    def add_note(self, case_id: str, actor: str, text: str, *, audit: dict[str, Any]) -> None:
        with self._tx() as conn:
            conn.execute("INSERT INTO case_notes(case_id, at, actor, text) VALUES (?,?,?,?)", (case_id, _now(), actor, text))
            conn.execute("UPDATE cases SET updated_at = ? WHERE id = ?", (_now(), case_id))
            self._append_audit(conn, **audit)

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            if row is None:
                return None
            reports = self._conn.execute(
                "SELECT * FROM case_reports WHERE case_id = ? ORDER BY added_at", (case_id,)
            ).fetchall()
            notes = self._conn.execute("SELECT * FROM case_notes WHERE case_id = ? ORDER BY id", (case_id,)).fetchall()
        return {
            "id": row["id"], "title": row["title"], "status": row["status"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "reports": [
                {"key": r["report_key"], "kind": r["kind"], "summary": r["summary"],
                 "evidence": json.loads(r["evidence_json"]), "added_at": r["added_at"]}
                for r in reports
            ],
            "notes": [{"at": n["at"], "actor": n["actor"], "text": n["text"]} for n in notes],
            "history": [entry for entry in self.list_audit(f"cases/{case_id}", limit=-1)
                        if entry["target"] == f"cases/{case_id}"],
        }

    def list_cases(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM case_reports r WHERE r.case_id = c.id) AS n_reports "
                "FROM cases c ORDER BY c.updated_at DESC"
            ).fetchall()
        return [
            {"id": r["id"], "title": r["title"], "status": r["status"], "created_at": r["created_at"],
             "updated_at": r["updated_at"], "reports": r["n_reports"]}
            for r in rows
        ]

    # ---------- labels ----------

    def set_label(self, *, target_kind: str, target_key: str, label: str, predicted: str, note: str,
                  audit: dict[str, Any]) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO labels VALUES (?,?,?,?,?,?) ON CONFLICT(target_kind, target_key) DO UPDATE SET "
                "label = excluded.label, predicted = excluded.predicted, at = excluded.at, note = excluded.note",
                (target_kind, target_key, label, predicted, _now(), note),
            )
            self._append_audit(conn, **audit)

    def get_label(self, target_kind: str, target_key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM labels WHERE target_kind = ? AND target_key = ?", (target_kind, target_key)
            ).fetchone()
        return dict(row) if row else None

    def list_labels(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM labels ORDER BY at DESC").fetchall()
        return [dict(r) for r in rows]

    # ---------- export / reset ----------

    def export(self) -> dict[str, Any]:
        ok, bad, count = self.verify_audit()
        return {
            "exported_at": _now(),
            "cases": [self.get_case(c["id"]) for c in self.list_cases()],
            "labels": self.list_labels(),
            "settings": {k: self.get_setting(k) for k in self._setting_keys()},
            "flagged_overlay": self.flagged_overlay(),
            "catalog_overlay": [
                {"merchant_id": m, "item_id": i, "price_paise": p} for (m, i), p in self.catalog_overlay().items()
            ],
            "qr_history": self.list_qr(limit=500),
            "admin_audit": list(reversed(self.list_audit(limit=-1))),
            "admin_audit_verify": {"ok": ok, "first_bad_index": bad, "count": count},
        }

    def _setting_keys(self) -> list[str]:
        with self._lock:
            return [r["key"] for r in self._conn.execute("SELECT key FROM settings ORDER BY key").fetchall()]

    def reset_admin_data(self, *, audit: dict[str, Any], preserve_configuration: bool = False) -> dict[str, Any]:
        """Clear cases, labels, settings, overlays and QR history. The admin audit is kept."""
        with self._tx() as conn:
            tables = ["case_notes", "case_reports", "cases", "labels", "qr_history"]
            if not preserve_configuration:
                tables.extend(["settings", "flagged_overlay", "catalog_overlay"])
            for table in tables:
                conn.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed table names
            conn.execute("DELETE FROM evidence WHERE kind NOT IN ('razorpay_intent', 'razorpay_order', 'razorpay_webhook')")
            return self._append_audit(conn, **audit)
