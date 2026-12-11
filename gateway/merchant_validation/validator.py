"""Independent merchant and payee VPA validation against gateway-owned data."""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

from pydantic import BaseModel, ConfigDict

_DATA_DIR = Path(__file__).resolve().parent
_DEFAULT_MERCHANTS_PATH = _DATA_DIR / "merchants.json"
_DEFAULT_FLAGGED_VPAS_PATH = _DATA_DIR / "flagged_vpas.json"


class MerchantFacts(BaseModel):
    """Factual verification output fed into the policy engine (never a decision)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    merchant_known: bool
    merchant_verified: bool
    payee_belongs_to_merchant: bool
    payee_flagged: bool


class MerchantRecord(BaseModel):
    """Single trusted merchant entry loaded from JSON."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    merchant_id: str
    name: str
    vpa: str
    verified: bool


def _canonical_ascii_vpa(vpa: str) -> str | None:
    """Return lowercased ASCII VPA when free of whitespace/non-ASCII spoofing."""
    if not vpa:
        return None
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in vpa):
        return None
    return vpa.lower()


def _normalized_for_risk_check(vpa: str) -> str:
    """Normalize NFKC/case/trim so cosmetic variations still match flagged VPAs."""
    return unicodedata.normalize("NFKC", vpa).strip().lower()


class TrustedRegistry:
    """In-memory view of trusted merchants and flagged VPAs loaded from JSON."""

    def __init__(
        self,
        merchants: dict[str, MerchantRecord],
        flagged_vpas: frozenset[str],
    ) -> None:
        self._merchants = merchants
        self._flagged_vpas = flagged_vpas

    def validate_payee(self, merchant_id: str, payee_vpa: str) -> MerchantFacts:
        """Verify merchant existence, verification flag, VPA ownership, and risk status."""
        record = self._merchants.get(merchant_id)
        canonical_vpa = _canonical_ascii_vpa(payee_vpa)
        risk_vpa = _normalized_for_risk_check(payee_vpa)

        merchant_known = record is not None
        merchant_verified = bool(record and record.verified)
        payee_belongs_to_merchant = bool(
            record is not None
            and canonical_vpa is not None
            and canonical_vpa == record.vpa.lower()
        )
        payee_flagged = risk_vpa in self._flagged_vpas

        return MerchantFacts(
            merchant_known=merchant_known,
            merchant_verified=merchant_verified,
            payee_belongs_to_merchant=payee_belongs_to_merchant,
            payee_flagged=payee_flagged,
        )


def load_trusted_registry(
    merchants_path: Path = _DEFAULT_MERCHANTS_PATH,
    flagged_path: Path = _DEFAULT_FLAGGED_VPAS_PATH,
) -> TrustedRegistry:
    """Load and validate trusted merchant registry and risk list JSON files."""
    raw_merchants = json.loads(merchants_path.read_text(encoding="utf-8"))
    merchants: dict[str, MerchantRecord] = {}
    for item in raw_merchants:
        record = MerchantRecord.model_validate(item)
        merchants[record.merchant_id] = record

    raw_flagged = json.loads(flagged_path.read_text(encoding="utf-8"))
    flagged_vpas = frozenset(_normalized_for_risk_check(vpa) for vpa in raw_flagged)
    return TrustedRegistry(merchants=merchants, flagged_vpas=flagged_vpas)


_registry: TrustedRegistry | None = None


def init_trusted_registry(
    merchants_path: Path = _DEFAULT_MERCHANTS_PATH,
    flagged_path: Path = _DEFAULT_FLAGGED_VPAS_PATH,
) -> TrustedRegistry:
    """Load trusted registry into module state at gateway startup."""
    global _registry
    _registry = load_trusted_registry(merchants_path=merchants_path, flagged_path=flagged_path)
    return _registry


def _get_registry() -> TrustedRegistry:
    global _registry
    if _registry is None:
        _registry = load_trusted_registry()
    return _registry


def validate_payee(merchant_id: str, payee_vpa: str) -> MerchantFacts:
    """Validate merchant_id and payee_vpa against the loaded trusted registry."""
    return _get_registry().validate_payee(merchant_id, payee_vpa)
