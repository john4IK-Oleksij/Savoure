import re

from django import template
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString

register = template.Library()

_BILINGUAL_CATEGORY_RE = re.compile(r"^\s*(.+?)\s*\(([^()]+)\)\s*$")


@register.filter(name="category_label")
def category_label(name: str | None, lang: str = "en") -> str:
    """
    Return the active-language label for bilingual category names stored as
    'Українська (English)' (e.g. 'Закуски (Appetizers)').
    Falls back to the original string if not in bilingual parenthesized format.
    """
    if not name:
        return ""
    raw = str(name).strip()
    match = _BILINGUAL_CATEGORY_RE.match(raw)
    if not match:
        return raw
    uk_part, en_part = match.group(1).strip(), match.group(2).strip()
    if str(lang).lower().startswith("uk"):
        return uk_part
    return en_part


@register.filter(name="format_editorial")
def format_editorial(text: str | None) -> SafeString:
    """
    Safely render plain-text editorial content into <h3> subheadings and <p> paragraphs.
    Short single-line blocks without terminal sentence punctuation (or prefixed with '### ')
    are rendered as <h3>; all other blocks as <p>. 100% XSS-safe via format_html.
    """
    if not text:
        return SafeString("")

    blocks = [b.strip() for b in str(text).replace("\r\n", "\n").split("\n\n") if b.strip()]
    parts: list[tuple[SafeString]] = []
    for block in blocks:
        is_single_line = "\n" not in block
        if block.startswith("### "):
            parts.append((format_html("<h3>{}</h3>", block[4:].strip()),))
        elif (
            is_single_line
            and len(block) <= 90
            and not block.endswith((".", "!", "?", ";", ","))
        ):
            parts.append((format_html("<h3>{}</h3>", block),))
        else:
            parts.append((format_html("<p>{}</p>", block),))

    return format_html_join("\n", "{}", parts)
