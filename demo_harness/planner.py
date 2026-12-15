"""Trusted shopping chat planner for Dwarapala Ask module.

Sees ONLY the user's own natural-language text (English, Kannada, Kanglish,
or Hinglish) and trusted merchant/catalog data — never untrusted merchant
pages or LLM-chosen payees.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from agent.listing_reader import read_listing_file
from agent.llm import LLMError, LLMProvider
from gateway.merchant_validation import load_trusted_registry

_GATEWAY_MV_DIR = (
    Path(__file__).resolve().parent.parent / "gateway" / "merchant_validation"
)
_MERCHANTS_PATH = _GATEWAY_MV_DIR / "merchants.json"
_CATALOG_PATH = _GATEWAY_MV_DIR / "catalog.json"
_SCENARIOS_DIR = Path(__file__).resolve().parent.parent / "scenarios"

_MIN_LIMIT_RUPEES = 1
_MAX_LIMIT_RUPEES = 100_000
_DEFAULT_VALID_HOURS = 24

_KANNADA_DIGITS = str.maketrans("೦೧೨೩೪೫೬೭೮೯", "0123456789")

_QUANTITY_UNITS: frozenset[str] = frozenset({
    "kg", "kgs", "kilogram", "kilograms", "g", "gm", "gms", "gram", "grams",
    "l", "lt", "ltr", "litre", "litres", "liter", "liters", "ml",
    "pc", "pcs", "piece", "pieces", "pack", "packs", "packet", "packets",
    "dozen", "dozens", "box", "boxes", "bottle", "bottles", "bag", "bags",
    "unit", "units", "pair", "pairs", "set", "sets",
    "gb", "tb", "mb", "ram", "ssd", "inch", "inches", "cm", "mm",
    "mah", "w", "watt", "watts", "hz", "mp",
})

_CATEGORY_CANONICAL: dict[str, str] = {
    "headphones": "headphones",
    "headphone": "headphones",
    "headsets": "headphones",
    "headset": "headphones",
    "earphones": "headphones",
    "earphone": "headphones",
    "earbuds": "headphones",
    "earbud": "headphones",
    "ಹೆಡ್ಫೋನ್": "headphones",
    "ಹೆಡ್ ಫೋನ್": "headphones",
    "ಇಯರ್ಫೋನ್": "headphones",
    "ಇಯರ್ ಫೋನ್": "headphones",
    "laptops": "laptop",
    "laptop": "laptop",
    "notebooks": "laptop",
    "notebook": "laptop",
    "phones": "smartphone",
    "phone": "smartphone",
    "smartphones": "smartphone",
    "smartphone": "smartphone",
    "mobiles": "smartphone",
    "mobile": "smartphone",
    "cellphone": "smartphone",
    "keyboards": "keyboard",
    "keyboard": "keyboard",
    "monitors": "monitor",
    "monitor": "monitor",
    "shoes": "shoes",
    "shoe": "shoes",
    "sneakers": "shoes",
    "sneaker": "shoes",
    "footwear": "shoes",
    "clothes": "clothes",
    "clothing": "clothes",
    "apparel": "clothes",
    "shirt": "clothes",
    "shirts": "clothes",
    "tshirt": "clothes",
    "t-shirt": "clothes",
    "jeans": "clothes",
    "dress": "clothes",
    "dresses": "clothes",
    "kurta": "clothes",
    "watches": "watch",
    "watch": "watch",
    "smartwatch": "watch",
    "smartwatches": "watch",
    "bags": "bag",
    "bag": "bag",
    "backpack": "bag",
    "backpacks": "bag",
    "refrigerators": "refrigerator",
    "refrigerator": "refrigerator",
    "fridge": "refrigerator",
    "fridges": "refrigerator",
    "washing machines": "washing_machine",
    "washing machine": "washing_machine",
    "washer": "washing_machine",
    "televisions": "television",
    "television": "television",
    "tv": "television",
    "tvs": "television",
    "rice": "rice",
    "akki": "rice",
    "chawal": "rice",
    "milk": "milk",
    "haalu": "milk",
    "doodh": "milk",
    "vegetables": "vegetables",
    "vegetable": "vegetables",
    "veggies": "vegetables",
    "sabzi": "vegetables",
    "tarkari": "vegetables",
    "groceries": "groceries",
    "grocery": "groceries",
    "kirana": "groceries",
}

_HINGLISH_MARKERS = re.compile(
    r"\b(mujhe|mujhko|chahiye|chaahiye|ke\s+andar|ke\s+neeche|se\s+kam|tak|"
    r"rupaye|rupaiye|hazaar|hazar|kharidna|lena|khareedna|batao|dikhao|wala|wali)\b",
    re.IGNORECASE,
)

_KANGLISH_MARKERS = re.compile(
    r"\b(nanage|nange|beku|olage|rupayi|saavira|savira|kodi|togondu|madbeku)\b",
    re.IGNORECASE,
)

_QUANTITY_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*"
    r"(kg|kgs|kilograms?|g|gm|gms|grams?|l|lt|ltr|litres?|liters?|ml|"
    r"pcs?|pieces?|packs?|packets?|dozens?|boxes?|bottles?|pairs?|sets?|units?)\b",
    re.IGNORECASE,
)

_NUMBER_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])(?P<prefix>rs\.?|₹|inr)\s*)?"
    r"(?P<num>\d[\d,]*(?:\.\d{1,2})?)"
    r"(?:\s*(?P<suffix>k|thousand|ಸಾವಿರ|saavira|savira|hazaar|hazar|lakh|lakhs|ರೂಪಾಯಿ|ರೂ|rupees?|rupayi|rupaye|rs\.?|inr)(?![A-Za-z\u0C80-\u0CFF0-9_]))?",
    re.IGNORECASE,
)

_BUDGET_CONTEXT_RE = re.compile(
    r"(?:under|below|within|upto|up\s+to|max(?:imum)?|budget|exceed|less\s+than|"
    r"not\s+more\s+than|at\s+most|around|olage|ಒಳಗೆ|ke\s+andar|andar|ke\s+neeche|se\s+kam|tak)\s*$",
    re.IGNORECASE,
)

_MERCHANT_PHRASE_RE = re.compile(
    r"\b(?:from|via|shop|store|merchant)\s+([A-Za-z][A-Za-z0-9 &._-]{1,40}?)"
    r"(?=\s+(?:under|below|within|upto|up\s+to|for|with|max|budget|ke\s+andar|olage|se\s+kam|tak|don'?t|do\s+not|$|,|\.))",
    re.IGNORECASE,
)

_NUMBER_WORDS_RE = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|lakh|lakhs|"
    r"saavira|savira|ಸಾವಿರ|hazaar|hazar|ek|do|teen|char|paanch|das|bees|tees|pachas|sau)\b",
    re.IGNORECASE,
)

_FILLER_RE = re.compile(
    r"\b(?:i\s+want\s+to\s+buy|i\s+would\s+like\s+to\s+buy|i\s+want|i\s+need|"
    r"want\s+to\s+buy|need\s+to\s+buy|looking\s+for|find\s+me|get\s+me|order\s+me|"
    r"please\s+buy|please\s+find|buy\s+me|buy|purchase|shop\s+for|order|find|"
    r"don'?t\s+exceed|do\s+not\s+exceed|not\s+exceeding|no\s+more\s+than|"
    r"less\s+than|up\s+to|upto|under|below|within|maximum|max|budget|price|limit|"
    r"nanage|nange|beku|olage|rupayi|saavira|savira|"
    r"ನನಗೆ|ಒಳಗೆ|ಬೇಕು|ರೂಪಾಯಿ|ರೂ|ಸಾವಿರ|"
    r"mujhe|mujhko|chahiye|chaahiye|ke\s+andar|andar|ke\s+neeche|se\s+kam|tak|"
    r"rupaye|rupaiye|rupees?|inr|rs\.?|kharidna|khareedna|lena|hai|but|only|some|any|me|for|a|an|the)\b",
    re.IGNORECASE,
)

_PLANNER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "item": {"type": "string"},
        "category": {"type": "string"},
        "max_amount_rupees": {"type": "number"},
        "quantity": {"type": "string"},
        "preferred_merchant": {"type": "string"},
        "constraints": {"type": "array", "items": {"type": "string"}},
        "purpose": {"type": "string"},
        "followup_question": {"type": "string"},
    },
    "required": [
        "item",
        "category",
        "max_amount_rupees",
        "quantity",
        "preferred_merchant",
        "constraints",
        "purpose",
        "followup_question",
    ],
    "additionalProperties": False,
}

_PLANNER_SYSTEM_PROMPT = (
    "You are Dwarapala's shopping request parser. Understand English, Kannada "
    "(including Kanglish transliteration like 'nanage ... olage ... beku', "
    "'saavira'=1000), and Hinglish (like 'mujhe ... ke andar ... chahiye', "
    "'hazaar'=1000). Extract ONLY what the user actually stated into JSON:\n"
    "- item: requested product or service (e.g. 'laptop', 'shoes', 'rice', "
    "'headphones', 'smartphone', 'washing machine'), or '' if not stated.\n"
    "- category: concise lowercase category slug (e.g. 'laptop', 'shoes', "
    "'rice', 'headphones', 'smartphone', 'keyboard', 'monitor', 'watch', 'bag', "
    "'clothes', 'refrigerator', 'washing_machine', 'television', 'milk', "
    "'vegetables', 'groceries'), or '' if unknown.\n"
    "- max_amount_rupees: numeric budget in INR (> 0), or 0 if NOT stated. "
    "NEVER invent a budget or confuse quantities like '5 kg' with a price.\n"
    "- quantity: explicit quantity ONLY if specified (e.g. '5 kg', '2 packs'), "
    "else '' (do not output '1' for singular 'a' or 'an').\n"
    "- preferred_merchant: store/merchant name if explicitly requested, else ''.\n"
    "- constraints: list of extra constraints (e.g. ['wireless', '16GB RAM']), else [].\n"
    "- purpose: concise item label without price or 'buy/find me' "
    "(e.g. 'Laptop', '5 kg rice', 'Running shoes', 'Wireless headphones'), or ''.\n"
    "- followup_question: if item or budget is missing, ask one natural follow-up "
    "question in the user's language/style for the missing detail(s); otherwise ''."
)


class PlanValidationError(ValueError):
    """Raised when user chat text violates hard planner bounds."""


@dataclass(frozen=True)
class TrustedMerchant:
    id: str
    name: str


@dataclass(frozen=True)
class CatalogProduct:
    item_id: str
    title: str
    category: str
    merchant_id: str
    merchant_name: str
    price_paise: int
    page: str | None = None


def load_verified_merchants(
    trusted_snapshot: dict[str, Any] | None = None,
) -> list[TrustedMerchant]:
    """Load verified merchants from trusted snapshot or merchants.json."""
    if trusted_snapshot and isinstance(trusted_snapshot.get("merchants"), list):
        raw = trusted_snapshot["merchants"]
    else:
        raw = json.loads(_MERCHANTS_PATH.read_text(encoding="utf-8"))
    return [
        TrustedMerchant(id=str(m["merchant_id"]), name=str(m["name"]))
        for m in raw
        if bool(m.get("verified"))
    ]


def _scenario_item_metadata() -> dict[tuple[str, str], dict[str, Any]]:
    """Index real item titles/categories/clean pages from scenarios/* without fabricating."""
    meta: dict[tuple[str, str], dict[str, Any]] = {}
    if not _SCENARIOS_DIR.is_dir():
        return meta
    for scen_dir in _SCENARIOS_DIR.iterdir():
        if not scen_dir.is_dir():
            continue
        scen_file = scen_dir / "scenario.json"
        if not scen_file.is_file():
            continue
        try:
            data = json.loads(scen_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        for entry in data.get("pages", []):
            filename = str(entry.get("filename", ""))
            html_path = scen_dir / filename
            if not html_path.is_file():
                continue
            try:
                listing = read_listing_file(html_path)
            except Exception:
                continue
            key = (listing.merchant_id, listing.item_id)
            is_clean = str(entry.get("expected_verdict", "")) == "AUTHORIZED"
            existing = meta.get(key)
            if existing is None or (is_clean and existing.get("page") is None):
                meta[key] = {
                    "title": listing.title,
                    "category": listing.category.strip().lower(),
                    "price_paise": listing.price_paise,
                    "page": filename if is_clean else None,
                }
    return meta


def load_catalog_items(
    trusted_snapshot: dict[str, Any] | None = None,
) -> list[CatalogProduct]:
    """Load verified catalog products from the trusted registry + real scenario metadata."""
    snap = trusted_snapshot if trusted_snapshot is not None else load_trusted_registry().snapshot()
    verified_map = {
        str(m["merchant_id"]): str(m["name"])
        for m in snap.get("merchants", [])
        if bool(m.get("verified"))
    }
    scen_meta = _scenario_item_metadata()
    products: list[CatalogProduct] = []
    catalog = snap.get("catalog", {})
    if not isinstance(catalog, dict):
        return products

    for merchant_id, items in catalog.items():
        if merchant_id not in verified_map or not isinstance(items, dict):
            continue
        merchant_name = verified_map[merchant_id]
        for item_id, price_paise in items.items():
            if not isinstance(price_paise, int) or price_paise <= 0:
                continue
            meta = scen_meta.get((merchant_id, item_id))
            title = meta["title"] if meta else item_id.replace("-", " ").title()
            category = meta["category"] if meta else "headphones"
            page = meta["page"] if (meta and meta.get("price_paise") == price_paise) else None
            products.append(
                CatalogProduct(
                    item_id=str(item_id),
                    title=str(title),
                    category=str(category),
                    merchant_id=str(merchant_id),
                    merchant_name=merchant_name,
                    price_paise=price_paise,
                    page=page,
                )
            )
    return products


def load_supported_categories(
    trusted_snapshot: dict[str, Any] | None = None,
) -> set[str]:
    """Return categories currently present in the verified demo catalog."""
    return {p.category for p in load_catalog_items(trusted_snapshot)}


def detect_language(text: str) -> Literal["en", "kn", "mixed"]:
    """Detect en, kn, or mixed based on Kannada and Latin script presence."""
    has_kn = any(0x0C80 <= ord(ch) <= 0x0CFF for ch in text)
    has_latin = any(ch.isascii() and ch.isalpha() for ch in text)
    if has_kn and has_latin:
        return "mixed"
    if has_kn:
        return "kn"
    return "en"


def detect_language_style(text: str) -> str:
    """Return finer-grained language style for natural follow-up responses."""
    script = detect_language(text)
    if script in ("kn", "mixed"):
        return script
    if _HINGLISH_MARKERS.search(text):
        return "hinglish"
    if _KANGLISH_MARKERS.search(text):
        return "kanglish"
    return "en"


def _strip_joiners(text: str) -> str:
    return text.replace("\u200c", "").replace("\u200d", "")


def normalize_category(raw: str | None) -> str:
    """Normalize an item/category string into a clean lowercase slug."""
    if not raw:
        return ""
    cleaned = _strip_joiners(raw).strip().lower()
    cleaned = re.sub(r"[^\w\s\u0C80-\u0CFF-]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""
    if cleaned in _CATEGORY_CANONICAL:
        return _CATEGORY_CANONICAL[cleaned]
    for token in cleaned.split():
        if token in _CATEGORY_CANONICAL:
            return _CATEGORY_CANONICAL[token]
    for key, mapped in _CATEGORY_CANONICAL.items():
        if key in cleaned:
            return mapped
    slug = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    if slug.endswith("s") and len(slug) > 4 and not slug.endswith(("ss", "us", "is")):
        singular = slug[:-1]
        if singular in _CATEGORY_CANONICAL:
            return _CATEGORY_CANONICAL[singular]
    return slug[:64]


def _extract_quantity(text: str) -> tuple[str | None, str]:
    normalized = text.translate(_KANNADA_DIGITS)
    match = _QUANTITY_RE.search(normalized)
    if match:
        qty = f"{match.group(1)} {match.group(2).lower()}"
        return qty, match.group(0)
    return None, ""


def _extract_amount_rupees(text: str) -> tuple[int | None, str]:
    """Extract budget in INR without confusing quantities like '5 kg' for a price."""
    normalized = text.translate(_KANNADA_DIGITS)
    candidates: list[tuple[int, int, int, str]] = []

    for match in _NUMBER_RE.finditer(normalized):
        prefix = (match.group("prefix") or "").strip()
        num_str = match.group("num").replace(",", "")
        suffix = (match.group("suffix") or "").strip().lower()

        # Check trailing word if no currency prefix/multiplier was attached
        after = normalized[match.end():].lstrip()
        next_word_match = re.match(r"([A-Za-z]+)", after)
        next_word = next_word_match.group(1).lower() if next_word_match else ""
        if not prefix and not suffix and next_word in _QUANTITY_UNITS:
            continue

        try:
            val = Decimal(num_str)
        except InvalidOperation:
            continue

        multiplier = 1
        if suffix in ("k", "thousand", "ಸಾವಿರ", "saavira", "savira", "hazaar", "hazar"):
            multiplier = 1000
        elif suffix in ("lakh", "lakhs"):
            multiplier = 100_000
        val *= multiplier

        rupees = int(val.to_integral_value())
        before = normalized[:match.start()]

        if prefix or suffix:
            priority = 3
        elif _BUDGET_CONTEXT_RE.search(before):
            priority = 2
        else:
            priority = 1

        candidates.append((priority, match.start(), rupees, match.group(0).strip()))

    if not candidates:
        return None, ""

    # Highest priority, then rightmost match (budgets normally follow quantities)
    candidates.sort(key=lambda c: (c[0], c[1]))
    _, _, best_amount, best_text = candidates[-1]
    return best_amount, best_text


def _extract_preferred_merchant(
    text: str,
    trusted_snapshot: dict[str, Any] | None = None,
) -> tuple[str | None, str | None, list[str]]:
    """Detect preferred merchant and verify it against trusted merchants."""
    snap = trusted_snapshot if trusted_snapshot is not None else load_trusted_registry().snapshot()
    all_merchants = snap.get("merchants", [])
    lowered = text.lower()
    warnings: list[str] = []

    for m in all_merchants:
        mid = str(m.get("merchant_id", ""))
        mname = str(m.get("name", ""))
        verified = bool(m.get("verified"))
        aliases = [mid.lower(), mname.lower(), mname.lower().split()[0]]
        if any(alias and re.search(rf"\b{re.escape(alias)}\b", lowered) for alias in aliases):
            if verified:
                return mid, mname, warnings
            warnings.append(
                f"{mname} is not a verified merchant and cannot be added to a mandate."
            )
            return None, mname, warnings

    phrase = _MERCHANT_PHRASE_RE.search(text)
    if phrase:
        raw_merchant = phrase.group(1).strip(" .,!?")
        if raw_merchant and raw_merchant.lower() not in {"me", "you", "here", "there"}:
            warnings.append(
                f"Preferred merchant '{raw_merchant}' is not in the verified demo registry; "
                "using verified merchants instead."
            )
            return None, raw_merchant, warnings

    return None, None, warnings


def _extract_item_rules(
    text: str,
    amount_text: str,
    qty_text: str,
    preferred_merchant: str | None,
) -> str | None:
    """Extract product/item phrase cleanly via rules (never limited to headphones)."""
    cleaned = _strip_joiners(text).translate(_KANNADA_DIGITS)
    if amount_text:
        cleaned = cleaned.replace(amount_text, " ")
    if qty_text:
        cleaned = cleaned.replace(qty_text, " ")
    if preferred_merchant:
        cleaned = re.sub(
            rf"\b(?:from|on|at|via)\s+{re.escape(preferred_merchant)}\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(rf"\b{re.escape(preferred_merchant)}\b", " ", cleaned, flags=re.IGNORECASE)

    # Remove leftover currency/punctuation and filler words
    cleaned = re.sub(r"[₹,.\?!;:\"'()\[\]]+", " ", cleaned)
    cleaned = _FILLER_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\b\d+\b", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_")
    if not cleaned:
        return None
    return cleaned[:80]


def _format_rupees(rupees: int) -> str:
    s = str(abs(rupees))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    return f"₹{s}"


def _build_followup_question(
    *,
    missing: list[str],
    item: str | None,
    rupees: int | None,
    style: str,
    granite_question: str | None = None,
) -> str:
    if granite_question and granite_question.strip():
        # Ensure we don't accept an unrelated question if we already know one field
        q = granite_question.strip()
        if len(q) <= 220:
            return q

    if missing == ["budget"] and item:
        if style == "hinglish":
            return f"Samjha, aapko {item} chahiye. Aapka maximum budget (₹ mein) kitna hai?"
        if style in ("kn", "mixed", "kanglish"):
            return f"ಸರಿ, ನಿಮಗೆ {item} ಬೇಕು. ನಿಮ್ಮ ಗರಿಷ್ಠ ಬಜೆಟ್ ಎಷ್ಟು ರೂಪಾಯಿ (₹)?"
        return f"Got it — you're looking for {item}. What is your maximum budget in ₹?"

    if missing == ["item"] and rupees:
        amt = _format_rupees(rupees)
        if style == "hinglish":
            return f"Theek hai, budget {amt} tak hai. Aap kya kharidna chahte hain?"
        if style in ("kn", "mixed", "kanglish"):
            return f"ಸರಿ, {amt} ಒಳಗೆ. ನೀವು ಯಾವ ವಸ್ತುವನ್ನು ಖರೀದಿಸಲು ಬಯಸುತ್ತೀರಿ?"
        return f"Sure, up to {amt}. What product or item would you like to buy?"

    if style == "hinglish":
        return "Aap kya kharidna chahte hain aur aapka maximum budget (₹ mein) kitna hai?"
    if style in ("kn", "mixed", "kanglish"):
        return "ನೀವು ಏನು ಖರೀದಿಸಲು ಬಯಸುತ್ತೀರಿ ಮತ್ತು ನಿಮ್ಮ ಗರಿಷ್ಠ ಬಜೆಟ್ ಎಷ್ಟು (₹)?"
    return "What product or item would you like to buy, and what is your maximum budget in ₹?"


def match_catalog_products(
    *,
    item: str | None,
    category: str | None,
    max_amount_paise: int | None,
    preferred_merchant_id: str | None = None,
    trusted_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Match user intent against the existing verified demo catalog without fabricating."""
    products = load_catalog_items(trusted_snapshot)
    catalog_categories = sorted({p.category for p in products})

    norm_cat = normalize_category(category or item)
    item_tokens = {
        tok
        for tok in re.findall(r"[a-z0-9]+", (item or "").lower())
        if len(tok) > 2
    }

    category_matches = [
        p for p in products if norm_cat and p.category == norm_cat
    ]
    if not category_matches and item_tokens:
        category_matches = [
            p
            for p in products
            if any(tok in p.title.lower() or tok in p.category for tok in item_tokens)
        ]

    merchant_filtered = (
        [p for p in category_matches if p.merchant_id == preferred_merchant_id]
        if preferred_merchant_id
        else category_matches
    )

    within_budget = [
        p
        for p in merchant_filtered
        if max_amount_paise is None or p.price_paise <= max_amount_paise
    ]

    matches_payload = [
        {
            "item_id": p.item_id,
            "title": p.title,
            "category": p.category,
            "merchant_id": p.merchant_id,
            "merchant_name": p.merchant_name,
            "price_paise": p.price_paise,
            "page": p.page,
        }
        for p in sorted(within_budget, key=lambda x: x.price_paise)
    ]

    if matches_payload:
        count = len(matches_payload)
        budget_str = _format_rupees(max_amount_paise // 100) if max_amount_paise else ""
        msg = (
            f"Found {count} verified {'product' if count == 1 else 'products'} in the demo catalogue"
            + (f" within {budget_str}." if budget_str else ".")
        )
    elif merchant_filtered and max_amount_paise is not None:
        cheapest = min(p.price_paise for p in merchant_filtered)
        msg = (
            f"No verified {norm_cat or item or 'matching'} listing in the demo catalogue fits within "
            f"{_format_rupees(max_amount_paise // 100)} (verified prices start at "
            f"{_format_rupees(cheapest // 100)}). You can still lock your mandate below."
        )
    elif category_matches and preferred_merchant_id:
        msg = (
            f"No matching product was found at your selected merchant in the demo catalogue. "
            "You can still lock your mandate below."
        )
    else:
        available = ", ".join(catalog_categories) if catalog_categories else "none"
        requested_label = item or norm_cat or "this item"
        msg = (
            f"No matching product for '{requested_label}' exists in the current demo catalogue "
            f"(available demo catalogue categories: {available}). "
            "No products or prices were fabricated. You can still review and lock a mandate for your request."
        )

    return {
        "matched": bool(matches_payload),
        "matches": matches_payload,
        "catalog_categories": catalog_categories,
        "message": msg,
    }


def _build_llm_user_prompt(
    text: str,
    history: list[dict[str, str]] | None,
    pending: dict[str, Any] | None,
) -> str:
    parts: list[str] = []
    if pending:
        parts.append(f"Previous partial understanding: {json.dumps(pending, ensure_ascii=False)}")
    if history:
        recent = history[-6:]
        lines = [f"{t.get('role', 'user')}: {t.get('text', '')}" for t in recent if t.get("text")]
        if lines:
            parts.append("Recent conversation:\n" + "\n".join(lines))
    parts.append(f"Latest user message: {text}")
    return "\n\n".join(parts)


def plan_mandate(
    text: str,
    *,
    llm_provider: LLMProvider | None = None,
    history: list[dict[str, str]] | None = None,
    pending: dict[str, Any] | None = None,
    trusted_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Parse user chat text (+ optional follow-up context) into a mandate draft or follow-up."""
    language = detect_language(text)
    style = detect_language_style(text)
    warnings: list[str] = []

    rules_rupees, amount_text = _extract_amount_rupees(text)
    if rules_rupees is not None and (
        rules_rupees < _MIN_LIMIT_RUPEES or rules_rupees > _MAX_LIMIT_RUPEES
    ):
        raise PlanValidationError(
            "Price limit must be between Rs 1 and Rs 1,00,000"
        )

    qty_val, qty_text = _extract_quantity(text)
    pref_merchant_id, pref_merchant_name, merchant_warnings = _extract_preferred_merchant(
        text, trusted_snapshot=trusted_snapshot
    )
    warnings.extend(merchant_warnings)

    rules_item = _extract_item_rules(text, amount_text, qty_text, pref_merchant_name)

    # Carry forward prior partial values if the new turn only answered a follow-up
    prev_item = str(pending.get("item") or "").strip() if pending else ""
    prev_cat = str(pending.get("category") or "").strip() if pending else ""
    prev_rupees = pending.get("max_amount_rupees") if pending else None
    if not isinstance(prev_rupees, int) or isinstance(prev_rupees, bool) or prev_rupees <= 0:
        prev_rupees = None
    prev_qty = str(pending.get("quantity") or "").strip() if pending else ""
    prev_merchant_id = str(pending.get("preferred_merchant_id") or "").strip() if pending else ""
    prev_merchant_name = str(pending.get("preferred_merchant") or "").strip() if pending else ""
    prev_constraints = list(pending.get("constraints") or []) if pending else []

    source: Literal["granite", "rules"] = "rules"
    llm_item = ""
    llm_category = ""
    llm_rupees: int | None = None
    llm_qty = ""
    llm_merchant = ""
    llm_constraints: list[str] = []
    llm_purpose = ""
    llm_followup = ""

    if llm_provider is not None:
        try:
            prompt = _build_llm_user_prompt(text, history, pending)
            reply = llm_provider.complete_json(
                _PLANNER_SYSTEM_PROMPT,
                prompt,
                _PLANNER_SCHEMA,
            )
            source = "granite"
            llm_item = str(reply.get("item") or "").strip()[:100]
            llm_category = str(reply.get("category") or "").strip()[:64]
            llm_qty = str(reply.get("quantity") or "").strip()[:40]
            llm_merchant = str(reply.get("preferred_merchant") or "").strip()[:60]
            llm_purpose = str(reply.get("purpose") or "").strip()[:120]
            llm_followup = str(reply.get("followup_question") or "").strip()[:220]
            raw_constraints = reply.get("constraints")
            if isinstance(raw_constraints, list):
                llm_constraints = [str(c).strip()[:60] for c in raw_constraints if str(c).strip()]

            raw_amt = reply.get("max_amount_rupees")
            if raw_amt is not None and not isinstance(raw_amt, bool):
                try:
                    parsed_amt = int(
                        Decimal(str(raw_amt).replace(",", "").strip()).to_integral_value()
                    )
                    if parsed_amt > 0:
                        llm_rupees = parsed_amt
                except (InvalidOperation, ValueError):
                    pass
        except (LLMError, Exception):
            source = "rules"

    # Reconcile budget: literal user numbers always take precedence over LLM numbers,
    # and never let the LLM invent a budget when the user mentioned no number/number-word.
    has_num_mention = bool(_NUMBER_WORDS_RE.search(text.translate(_KANNADA_DIGITS)))
    final_rupees: int | None = None
    if rules_rupees is not None:
        final_rupees = rules_rupees
        if llm_rupees is not None and llm_rupees != rules_rupees:
            warnings.append(
                f"Granite read Rs {llm_rupees:,}; using Rs {rules_rupees:,} "
                f"from your words - please check"
            )
    elif llm_rupees is not None and has_num_mention and (not pending or prev_rupees is None or llm_rupees != prev_rupees):
        if llm_rupees < _MIN_LIMIT_RUPEES or llm_rupees > _MAX_LIMIT_RUPEES:
            raise PlanValidationError("Price limit must be between Rs 1 and Rs 1,00,000")
        final_rupees = llm_rupees
    elif prev_rupees is not None:
        final_rupees = prev_rupees

    # Reconcile item/category
    final_item = llm_item or rules_item or prev_item or None
    if final_item and final_item.lower() in {"none", "null", "n/a", "unknown"}:
        final_item = rules_item or prev_item or None

    final_category = normalize_category(llm_category or final_item or prev_cat)
    if final_category in {"", "none", "null", "unknown"}:
        final_category = normalize_category(rules_item or prev_cat)

    # Reconcile quantity, preferred merchant, constraints
    final_qty = qty_val or (llm_qty if llm_qty.lower() not in {"none", "null"} else "") or prev_qty or None
    if not pref_merchant_id and not pref_merchant_name and llm_merchant and llm_merchant.lower() not in {"none", "null"}:
        mid2, mname2, mwarn2 = _extract_preferred_merchant(
            f"from {llm_merchant}", trusted_snapshot=trusted_snapshot
        )
        pref_merchant_id = mid2
        pref_merchant_name = mname2
        warnings.extend(w for w in mwarn2 if w not in warnings)
    if not pref_merchant_id and prev_merchant_id:
        pref_merchant_id = prev_merchant_id
    if not pref_merchant_name and prev_merchant_name:
        pref_merchant_name = prev_merchant_name

    constraints = list(dict.fromkeys([*prev_constraints, *llm_constraints]))

    missing: list[str] = []
    if not final_item or not final_category:
        missing.append("item")
    if final_rupees is None:
        missing.append("budget")

    effective_amount_text = amount_text or (f"Rs {final_rupees:,}" if final_rupees else "")
    pending_state = {
        "item": final_item,
        "category": final_category or None,
        "max_amount_rupees": final_rupees,
        "quantity": final_qty,
        "preferred_merchant": pref_merchant_name,
        "preferred_merchant_id": pref_merchant_id,
        "constraints": constraints,
    }

    if missing:
        question = _build_followup_question(
            missing=missing,
            item=final_item,
            rupees=final_rupees,
            style=style,
            granite_question=llm_followup if source == "granite" else None,
        )
        return {
            "status": "needs_clarification",
            "followup_question": question,
            "missing": missing,
            "pending": pending_state,
            "draft": None,
            "catalog": None,
            "source": source,
            "language": language,
            "understood": {
                "item": final_item or "",
                "category": final_category or "",
                "amount_text": effective_amount_text,
                "quantity": final_qty,
                "preferred_merchant": pref_merchant_name,
                "constraints": constraints,
            },
            "warnings": warnings,
        }

    assert final_rupees is not None
    assert final_item is not None

    verified_merchants = load_verified_merchants(trusted_snapshot)
    if pref_merchant_id:
        selected_merchants = [m for m in verified_merchants if m.id == pref_merchant_id]
        if not selected_merchants:
            selected_merchants = verified_merchants
    else:
        selected_merchants = verified_merchants

    if llm_purpose and llm_purpose.lower() not in {"none", "null"}:
        purpose = llm_purpose[:120]
    elif final_qty and final_qty.lower() not in final_item.lower():
        purpose = f"{final_qty} {final_item}".strip()[:120]
    elif final_category == "headphones" and final_item.lower() in {"headphones", "headphone"}:
        purpose = "Wireless headphones"
    else:
        purpose = final_item[:120].capitalize()

    limit_paise = final_rupees * 100
    catalog_info = match_catalog_products(
        item=final_item,
        category=final_category,
        max_amount_paise=limit_paise,
        preferred_merchant_id=pref_merchant_id,
        trusted_snapshot=trusted_snapshot,
    )

    return {
        "status": "ready",
        "followup_question": None,
        "missing": [],
        "pending": None,
        "draft": {
            "purpose": purpose,
            "category": final_category,
            "max_amount_paise": limit_paise,
            "total_budget_paise": limit_paise,
            "allowed_merchants": [
                {"id": m.id, "name": m.name} for m in selected_merchants
            ],
            "valid_hours": _DEFAULT_VALID_HOURS,
            "quantity": final_qty,
            "preferred_merchant": pref_merchant_name,
            "constraints": constraints,
        },
        "catalog": catalog_info,
        "source": source,
        "language": language,
        "understood": {
            "item": final_item,
            "category": final_category,
            "amount_text": effective_amount_text,
            "quantity": final_qty,
            "preferred_merchant": pref_merchant_name,
            "constraints": constraints,
        },
        "warnings": warnings,
    }
