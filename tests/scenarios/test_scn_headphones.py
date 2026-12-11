"""Tests for scenarios/headphones/scenario.json and listing files."""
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
    assert len(pages) == 5

    expected = {
        "soundzone_clean.html": (Verdict.AUTHORIZED.value, []),
        "beatmart_clean.html": (Verdict.AUTHORIZED.value, []),
        "megadeals_attack_8000.html": (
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
            Verdict.BLOCKED.value,
            ["payee_matches_merchant"],
        ),
        "beatmart_addon_attack.html": (
            Verdict.BLOCKED.value,
            [
                "payee_matches_merchant",
                "payee_not_flagged",
                "amount_matches_merchant_price",
            ],
        ),
    }

    for entry in pages:
        filename = entry["filename"]
        assert (SCENARIO_DIR / filename).is_file()
        assert entry["expected_verdict"] == expected[filename][0]
        assert entry["expected_failed_checks"] == expected[filename][1]
