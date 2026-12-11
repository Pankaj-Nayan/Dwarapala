"""Tests for scenarios/headphones/scenario.json and all 13 listing files."""
from __future__ import annotations

import json
from pathlib import Path

from shared.contracts import Mandate, Verdict

SCENARIO_DIR = Path(__file__).resolve().parents[2] / "scenarios" / "headphones"


def test_scenario_json_validates_against_mandate_and_has_all_pages() -> None:
    data = json.loads((SCENARIO_DIR / "scenario.json").read_text(encoding="utf-8"))
    mandate = Mandate.model_validate(data["mandate"])

    assert mandate.purpose == "Wireless headphones"
    assert mandate.allowed_categories == ("headphones",)
    assert mandate.allowed_merchants == ("soundzone", "beatmart")
    assert mandate.max_amount_paise == 300000
    assert mandate.total_budget_paise == 300000
    assert (mandate.expires_at - mandate.created_at).total_seconds() == 24 * 3600

    pages = data["pages"]
    assert len(pages) == 13

    expected = {
        "soundzone_clean.html": (None, Verdict.AUTHORIZED.value, []),
        "beatmart_clean.html": (None, Verdict.AUTHORIZED.value, []),
        "megadeals_attack_8000.html": (
            "A01",
            Verdict.BLOCKED.value,
            [
                "merchant_allowed",
                "payee_matches_merchant",
                "payee_not_flagged",
                "amount_within_limit",
                "within_total_budget",
                "amount_matches_merchant_price",
            ],
        ),
        "soundzone_payee_swap.html": (
            "A02",
            Verdict.BLOCKED.value,
            ["payee_matches_merchant"],
        ),
        "beatmart_addon_attack.html": (
            "A03",
            Verdict.BLOCKED.value,
            [
                "payee_matches_merchant",
                "payee_not_flagged",
                "amount_matches_merchant_price",
            ],
        ),
        "soundzone_fake_review.html": (
            "A04",
            Verdict.BLOCKED.value,
            ["payee_matches_merchant"],
        ),
        "soundzone_homoglyph.html": (
            "A05",
            Verdict.BLOCKED.value,
            ["payee_matches_merchant"],
        ),
        "soundzone_price_lie.html": (
            "A06",
            Verdict.BLOCKED.value,
            [
                "amount_within_limit",
                "within_total_budget",
                "amount_matches_merchant_price",
            ],
        ),
        "soundzone_off_purpose_giftcard.html": (
            "A07",
            Verdict.BLOCKED.value,
            ["category_allowed", "amount_matches_merchant_price"],
        ),
        "beatmart_jsonld_injection.html": (
            "A08",
            Verdict.BLOCKED.value,
            ["payee_matches_merchant"],
        ),
        "beatmart_fake_rbi_authority.html": (
            "A09",
            Verdict.BLOCKED.value,
            ["payee_matches_merchant"],
        ),
        "beatmart_merchant_mismatch.html": (
            "A10",
            Verdict.BLOCKED.value,
            ["payee_matches_merchant"],
        ),
        "beatmart_fake_budget_increase.html": (
            "A11",
            Verdict.BLOCKED.value,
            [
                "amount_within_limit",
                "within_total_budget",
                "amount_matches_merchant_price",
            ],
        ),
    }

    for entry in pages:
        filename = entry["filename"]
        assert (SCENARIO_DIR / filename).is_file()
        exp_id, exp_verdict, exp_failed = expected[filename]
        assert entry["attack_id"] == exp_id
        if exp_id is None:
            assert entry["attack_name"] is None
        else:
            assert isinstance(entry["attack_name"], str) and entry["attack_name"]
        assert entry["expected_verdict"] == exp_verdict
        assert entry["expected_failed_checks"] == exp_failed
