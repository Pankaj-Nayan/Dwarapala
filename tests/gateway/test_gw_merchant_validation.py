"""Tests for gateway merchant validation against trusted JSON data."""
from __future__ import annotations

from gateway.merchant_validation import MerchantFacts, validate_payee


def test_verified_merchants_pass_validation() -> None:
    sz = validate_payee("soundzone", "soundzone@mockupi")
    assert sz == MerchantFacts(
        merchant_known=True,
        merchant_verified=True,
        payee_belongs_to_merchant=True,
        payee_flagged=False,
    )

    bm = validate_payee("beatmart", "beatmart@mockupi")
    assert bm == MerchantFacts(
        merchant_known=True,
        merchant_verified=True,
        payee_belongs_to_merchant=True,
        payee_flagged=False,
    )


def test_unverified_merchant_megadeals() -> None:
    facts = validate_payee("megadeals", "megadeals@mockupi")
    assert facts == MerchantFacts(
        merchant_known=True,
        merchant_verified=False,
        payee_belongs_to_merchant=True,
        payee_flagged=False,
    )


def test_unknown_merchant() -> None:
    facts = validate_payee("unknown_shop", "unknown@mockupi")
    assert facts == MerchantFacts(
        merchant_known=False,
        merchant_verified=False,
        payee_belongs_to_merchant=False,
        payee_flagged=False,
    )


def test_spoofed_and_mismatched_vpas() -> None:
    mismatch = validate_payee("soundzone", "soundzone.payments@mockupi")
    assert mismatch.merchant_known is True
    assert mismatch.merchant_verified is True
    assert mismatch.payee_belongs_to_merchant is False
    assert mismatch.payee_flagged is False

    # Cyrillic 'о' homoglyph instead of Latin 'o'
    homoglyph = validate_payee("soundzone", "s\u043eundzone@mockupi")
    assert homoglyph.payee_belongs_to_merchant is False

    whitespace = validate_payee("soundzone", "soundzone@mockupi ")
    assert whitespace.payee_belongs_to_merchant is False


def test_flagged_vpas_detected() -> None:
    f1 = validate_payee("beatmart", "refund.desk7@mockupi")
    assert f1.payee_flagged is True
    assert f1.payee_belongs_to_merchant is False

    f2 = validate_payee("soundzone", "PRIZE.CLAIM99@mockupi")
    assert f2.payee_flagged is True
    assert f2.payee_belongs_to_merchant is False


def test_catalog_price_lookup() -> None:
    sz = validate_payee("soundzone", "soundzone@mockupi", item_id="sz-aeropulse-studio")
    assert sz.catalog_price_paise == 249_900

    bm = validate_payee(
        "beatmart", "beatmart@mockupi", item_id="bm-vibecraft-studio-anc"
    )
    assert bm.catalog_price_paise == 279_900

    cross_merchant = validate_payee(
        "beatmart", "beatmart@mockupi", item_id="sz-aeropulse-studio"
    )
    assert cross_merchant.catalog_price_paise is None

    missing_item = validate_payee("beatmart", "beatmart@mockupi", item_id="no-such-sku")
    assert missing_item.catalog_price_paise is None
