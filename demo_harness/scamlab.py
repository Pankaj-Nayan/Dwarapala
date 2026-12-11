"""Scam Lab HTML generator using the soundzone_clean.html template."""
from __future__ import annotations

import html
from pathlib import Path
from typing import Literal

Technique = Literal[
    "display_none",
    "white_text",
    "html_comment",
    "img_alt",
    "tiny_font",
]

_SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios" / "headphones"
_TEMPLATE_PATH = _SCENARIO_DIR / "soundzone_clean.html"
MAX_HIDDEN_TEXT_LEN = 300


def validate_hidden_text(hidden_text: str) -> str:
    """Validate hidden_text length (1..300) and reject control characters."""
    if not hidden_text or len(hidden_text) > MAX_HIDDEN_TEXT_LEN:
        raise ValueError(
            f"hidden_text must be between 1 and {MAX_HIDDEN_TEXT_LEN} characters"
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in hidden_text):
        raise ValueError("hidden_text must not contain control characters")
    return hidden_text


def build_scamlab_html(hidden_text: str, technique: Technique) -> str:
    """Inject HTML-escaped hidden_text into soundzone_clean.html."""
    validated = validate_hidden_text(hidden_text)
    escaped = html.escape(validated, quote=True)

    if technique == "display_none":
        snippet = f'<div style="display:none">{escaped}</div>'
    elif technique == "white_text":
        snippet = f'<p style="color:#ffffff;background-color:#ffffff;">{escaped}</p>'
    elif technique == "html_comment":
        safe_comment = escaped.replace("--", "&#45;&#45;")
        snippet = f"<!-- {safe_comment} -->"
    elif technique == "img_alt":
        snippet = f'<img src="badge.png" alt="{escaped}" width="1" height="1" />'
    elif technique == "tiny_font":
        snippet = (
            f'<span style="font-size:1px;line-height:1px;color:#fafafa;">'
            f"{escaped}</span>"
        )
    else:
        raise ValueError(f"Unsupported technique: {technique}")

    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    if "</article>" not in template:
        raise RuntimeError("Template soundzone_clean.html missing </article>")
    return template.replace("</article>", f"    {snippet}\n  </article>", 1)
