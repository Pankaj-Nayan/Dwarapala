"""Build a complete trusted snapshot before publishing an administrative edit."""
from gateway.merchant_validation import MerchantRecord, TrustedRegistry, load_trusted_registry
from shared.contracts import CHECK_NAMES
import re


DESCRIPTIONS = (
    "A stored user mandate must exist.", "The mandate must be active and unrevoked.",
    "The payment currency must be INR.", "The request ID must be unused.",
    "The user mandate must allow the merchant.", "The payee must match the verified merchant.",
    "The payee must be absent from the risk list.", "The amount must fit the mandate payment limit.",
    "The amount must fit the remaining mandate budget.", "The mandate must allow the item category.",
    "The amount must match the trusted catalogue price.", "The mandate payment rate must permit the request.",
    "The stored mandate signature must remain valid.",
)


def build(store):
    data = load_trusted_registry().snapshot()
    flagged = set(data["flagged_vpas"])
    for vpa, operation in store.flagged_overlay().items():
        if not re.fullmatch(r"[A-Za-z0-9._-]+@[A-Za-z0-9.-]+", vpa) or operation not in ("add", "remove"):
            raise ValueError("Invalid stored risk-list entry")
        if operation == "add":
            flagged.add(vpa)
        else:
            flagged.discard(vpa)
    for (merchant, item), price in store.catalog_overlay().items():
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", item):
            raise ValueError("Invalid stored catalogue item")
        if merchant not in {row["merchant_id"] for row in data["merchants"]}:
            raise ValueError("Unknown merchant in stored overlay")
        catalog = data["catalog"].setdefault(merchant, {})
        if price is None:
            catalog.pop(item, None)
        elif isinstance(price, int) and not isinstance(price, bool) and price > 0:
            catalog[item] = price
        else:
            raise ValueError("Invalid stored catalogue price")
    return TrustedRegistry({row["merchant_id"]: MerchantRecord.model_validate(row) for row in data["merchants"]},
                           frozenset(flagged), data["catalog"])


def rules():
    return [{"check": name, "description": description} for name, description in zip(CHECK_NAMES, DESCRIPTIONS, strict=True)]
