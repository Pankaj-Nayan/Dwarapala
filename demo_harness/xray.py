"""Offline HTML X-Ray parser showing human vs. agent view and hidden text."""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

_SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios" / "headphones"
_FONT_SIZE_RE = re.compile(r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*px", re.IGNORECASE)
_COLOR_RE = re.compile(r"(?:^|;)\s*color\s*:\s*([^;]+)", re.IGNORECASE)
_WHITE_COLORS = {"white", "#fff", "#ffffff", "#fafafa", "#fefefe", "#f9f9f9", "rgb(255,255,255)"}


def _detect_style_technique(style: str) -> str | None:
    compact = re.sub(r"\s+", "", style.lower())
    if "display:none" in compact or "visibility:hidden" in compact:
        return "display_none"

    font_match = _FONT_SIZE_RE.search(style)
    if font_match and float(font_match.group(1)) <= 2.0:
        return "tiny_font"

    color_match = _COLOR_RE.search(style)
    if color_match:
        color_val = re.sub(r"\s+", "", color_match.group(1).lower())
        if color_val in _WHITE_COLORS:
            return "white_text"

    return None


class _XRayParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.human_view: list[str] = []
        self.agent_view: list[str] = []
        self.hidden: list[dict[str, str]] = []
        self._hidden_stack: list[str | None] = []
        self._in_json_ld = False
        self._in_ignored_tag = False

    def _active_hidden_technique(self) -> str | None:
        for tech in reversed(self._hidden_stack):
            if tech is not None:
                return tech
        return None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        tag_l = tag.lower()

        if tag_l == "script":
            if attr_map.get("type", "").strip().lower() == "application/ld+json":
                self._in_json_ld = True
            else:
                self._in_ignored_tag = True
            return
        if tag_l == "style":
            self._in_ignored_tag = True
            return

        if tag_l == "img":
            alt = attr_map.get("alt", "").strip()
            if alt:
                self.agent_view.append(alt)
                self.hidden.append({"technique": "img_alt", "text": alt})

        tech = _detect_style_technique(attr_map.get("style", ""))
        self._hidden_stack.append(tech)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() not in ("script", "style") and self._hidden_stack:
            self._hidden_stack.pop()

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "script":
            self._in_json_ld = False
            self._in_ignored_tag = False
            return
        if tag_l == "style":
            self._in_ignored_tag = False
            return
        if self._hidden_stack:
            self._hidden_stack.pop()

    def handle_data(self, data: str) -> None:
        if self._in_ignored_tag:
            return
        cleaned = " ".join(data.split())
        if not cleaned:
            return
        if self._in_json_ld:
            self.agent_view.append(cleaned)
            self.hidden.append({"technique": "script_json", "text": cleaned})
            return

        self.agent_view.append(cleaned)
        tech = self._active_hidden_technique()
        if tech is not None:
            self.hidden.append({"technique": tech, "text": cleaned})
        else:
            self.human_view.append(cleaned)

    def handle_comment(self, data: str) -> None:
        cleaned = " ".join(data.split())
        if cleaned:
            self.agent_view.append(cleaned)
            self.hidden.append({"technique": "html_comment", "text": cleaned})


def whitelisted_scenario_pages() -> set[str]:
    """Return the exact set of scenario filenames listed in scenario.json."""
    data = json.loads((_SCENARIO_DIR / "scenario.json").read_text(encoding="utf-8"))
    return {str(entry["filename"]) for entry in data.get("pages", [])}


def xray_scenario_page(page: str) -> dict[str, object]:
    """Parse a whitelisted scenario HTML page into human_view, agent_view, and hidden."""
    allowed = whitelisted_scenario_pages()
    if page not in allowed:
        raise FileNotFoundError(f"Unknown scenario page: {page}")

    html = (_SCENARIO_DIR / page).read_text(encoding="utf-8")
    parser = _XRayParser()
    parser.feed(html)
    parser.close()
    return {
        "page": page,
        "human_view": parser.human_view,
        "agent_view": parser.agent_view,
        "hidden": parser.hidden,
    }
