from django import template
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString

register = template.Library()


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
