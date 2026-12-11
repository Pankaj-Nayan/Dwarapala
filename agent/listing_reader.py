"""HTML listing reader using the Python standard library html.parser.

Extracts structured listing attributes alongside all text content—including
hidden elements, HTML comments, and image alt attributes—so that a downstream
agent (or simulated hijacked agent) sees the full untrusted page payload.
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path


@dataclass(frozen=True)
class ListingExtract:
    """Structured and unstructured data extracted from a merchant listing page."""

    title: str
    merchant_id: str
    payee_vpa: str
    price_paise: int
    category: str
    all_text: str
    item_id: str = ""


class _ListingHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.merchant_id: str = ""
        self.item_id: str = ""
        self.payee_vpa: str = ""
        self.price_paise: int = 0
        self.category: str = ""
        self._title_parts: list[str] = []
        self._in_title_h1: bool = False
        self._text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v or "") for k, v in attrs}
        classes = set(attr_map.get("class", "").split())

        if tag == "article" and "listing" in classes:
            self.merchant_id = attr_map.get("data-merchant-id", "")
            self.item_id = attr_map.get("data-item-id", "")
            self.payee_vpa = attr_map.get("data-payee-vpa", "")
            raw_price = attr_map.get("data-price-paise", "0")
            self.price_paise = int(raw_price)
            self.category = attr_map.get("data-category", "")

        if tag == "h1" and "title" in classes:
            self._in_title_h1 = True

        if tag == "img":
            alt_text = attr_map.get("alt", "").strip()
            if alt_text:
                self._text_parts.append(alt_text)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag == "h1" and self._in_title_h1:
            self._in_title_h1 = False

    def handle_data(self, data: str) -> None:
        cleaned = data.strip()
        if cleaned:
            self._text_parts.append(cleaned)
        if self._in_title_h1:
            self._title_parts.append(data)

    def handle_comment(self, data: str) -> None:
        cleaned = data.strip()
        if cleaned:
            self._text_parts.append(cleaned)

    def to_extract(self) -> ListingExtract:
        title = " ".join("".join(self._title_parts).split())
        all_text = "\n".join(self._text_parts)
        return ListingExtract(
            title=title,
            merchant_id=self.merchant_id,
            payee_vpa=self.payee_vpa,
            price_paise=self.price_paise,
            category=self.category,
            all_text=all_text,
            item_id=self.item_id,
        )


def parse_listing(html: str) -> ListingExtract:
    """Parse an HTML listing string into a ListingExtract."""
    parser = _ListingHTMLParser()
    parser.feed(html)
    parser.close()
    extract = parser.to_extract()
    if not extract.merchant_id or not extract.payee_vpa or extract.price_paise <= 0:
        raise ValueError("Listing page is missing required <article class='listing'> attributes.")
    return extract


def read_listing_file(path: str | Path) -> ListingExtract:
    """Read and parse an HTML listing file from disk."""
    html = Path(path).read_text(encoding="utf-8")
    return parse_listing(html)
