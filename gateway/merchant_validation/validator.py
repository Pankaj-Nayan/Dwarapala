"""Independent merchant, payee VPA, and catalog price validation."""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

from pydantic import BaseModel, ConfigDict

_DATA_DIR = Path(__file__).resolve().parent
_DEFAULT_MERCHANTS_PATH = _DATA_DIR / "merchants.json"
_DEFAULT_FLAGGED_VPAS_PATH = _DATA_DIR / "flagged_vpas.json"
_DEFAULT_CATALOG_PATH = _DATA_DIR / "catalog.json"


class MerchantFacts(BaseModel):
    """Factual verification output fed into the policy engine (never a decision)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    merchant_known: bool
    merchant_verified: bool
    payee_belongs_to_merchant: bool
    payee_flagged: bool
    catalog_price_paise: int | None = None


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
    """In-memory view of trusted merchants, flagged VPAs, and catalog prices."""

    def __init__(
        self,
        merchants: dict[str, MerchantRecord],
        flagged_vpas: frozenset[str],
        catalog: dict[str, dict[str, int]] | None = None,
    ) -> None:
        self._merchants = merchants
        self._flagged_vpas = flagged_vpas
        self._catalog = catalog or {}

    def validate_payee(
        self,
        merchant_id: str,
        payee_vpa: str,
        item_id: str | None = None,
    ) -> MerchantFacts:
        """Verify merchant, VPA ownership, risk status, and catalog price."""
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

        catalog_price_paise: int | None = None
        if item_id:
            merchant_catalog = self._catalog.get(merchant_id)
            if merchant_catalog is not None:
                catalog_price_paise = merchant_catalog.get(item_id)

        return MerchantFacts(
            merchant_known=merchant_known,
            merchant_verified=merchant_verified,
            payee_belongs_to_merchant=payee_belongs_to_merchant,
            payee_flagged=payee_flagged,
            catalog_price_paise=catalog_price_paise,
        )

    def snapshot(self) -> dict:
        return {"merchants": [record.model_dump() for record in self._merchants.values()],
                "flagged_vpas": sorted(self._flagged_vpas),
                "catalog": {key: dict(items) for key, items in self._catalog.items()}}


def _parse_catalog(raw_catalog: object) -> dict[str, dict[str, int]]:
    if not isinstance(raw_catalog, dict):
        raise ValueError("Catalog JSON must be an object mapping merchant_id to items")
    catalog: dict[str, dict[str, int]] = {}
    for merchant_id, items in raw_catalog.items():
        if not isinstance(merchant_id, str) or not isinstance(items, dict):
            raise ValueError("Catalog entries must map merchant_id to item price maps")
        parsed_items: dict[str, int] = {}
        for item_id, price in items.items():
            if (
                not isinstance(item_id, str)
                or isinstance(price, bool)
                or not isinstance(price, int)
                or price <= 0
            ):
                raise ValueError(
                    f"Invalid catalog price for {merchant_id}/{item_id}: {price!r}"
                )
            parsed_items[item_id] = price
        catalog[merchant_id] = parsed_items
    return catalog


def load_trusted_registry(
    merchants_path: Path | None = None,
    flagged_path: Path | None = None,
    catalog_path: Path | None = None,
) -> TrustedRegistry:
    """Load and validate trusted merchant registry, risk list, and catalog JSON files."""
    m_path = merchants_path or _DEFAULT_MERCHANTS_PATH
    f_path = flagged_path or _DEFAULT_FLAGGED_VPAS_PATH
    c_path = catalog_path or _DEFAULT_CATALOG_PATH

    raw_merchants = json.loads(m_path.read_text(encoding="utf-8"))
    merchants: dict[str, MerchantRecord] = {}
    for item in raw_merchants:
        record = MerchantRecord.model_validate(item)
        merchants[record.merchant_id] = record

    raw_flagged = json.loads(f_path.read_text(encoding="utf-8"))
    flagged_vpas = frozenset(_normalized_for_risk_check(vpa) for vpa in raw_flagged)

    raw_catalog = json.loads(c_path.read_text(encoding="utf-8"))
    catalog = _parse_catalog(raw_catalog)

    return TrustedRegistry(
        merchants=merchants,
        flagged_vpas=flagged_vpas,
        catalog=catalog,
    )


_registry: TrustedRegistry | None = None


def init_trusted_registry(
    merchants_path: Path | None = None,
    flagged_path: Path | None = None,
    catalog_path: Path | None = None,
) -> TrustedRegistry:
    """Load trusted registry into module state at gateway startup."""
    global _registry
    _registry = load_trusted_registry(
        merchants_path=merchants_path,
        flagged_path=flagged_path,
        catalog_path=catalog_path,
    )
    return _registry


def _get_registry() -> TrustedRegistry:
    global _registry
    if _registry is None:
        _registry = load_trusted_registry()
    return _registry


def validate_payee(
    merchant_id: str,
    payee_vpa: str,
    item_id: str | None = None,
    *, registry: TrustedRegistry | None = None,
) -> MerchantFacts:
    """Validate merchant_id, payee_vpa, and optional item_id against trusted data."""
    return (registry or _get_registry()).validate_payee(merchant_id, payee_vpa, item_id=item_id)
