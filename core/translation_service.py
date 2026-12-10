"""
Translation service for Savoure (Google Cloud Translation API v2 primary).
Never called on page views — only triggered explicitly by staff/admin button.
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request


class TranslationServiceError(Exception):
    """Raised when translation provider is unconfigured or returns an error."""


def translate_en_to_uk(texts: list[str]) -> list[str]:
    """
    Translate a list of English strings to Ukrainian using Google Cloud Translation API v2.
    Requires GOOGLE_TRANSLATE_API_KEY in environment variables.
    """
    if not texts:
        return []

    api_key = os.getenv("GOOGLE_TRANSLATE_API_KEY", "").strip()
    if not api_key:
        raise TranslationServiceError(
            "GOOGLE_TRANSLATE_API_KEY не налаштовано в змінних середовища."
        )

    cleaned = [str(t)[:5000] for t in texts]
    endpoint = (
        "https://translation.googleapis.com/language/translate/v2?"
        + urllib.parse.urlencode({"key": api_key})
    )
    payload = json.dumps(
        {
            "q": cleaned,
            "source": "en",
            "target": "uk",
            "format": "text",
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = data.get("data", {}).get("translations", [])
        return [item.get("translatedText", "") for item in items]
    except urllib.error.HTTPError as exc:
        raise TranslationServiceError(
            f"Помилка Google Translate API (HTTP {exc.code}). Перевірте ключ або квоту."
        ) from exc
    except Exception as exc:
        raise TranslationServiceError(
            "Не вдалося з'єднатися з Google Translate API. Спробуйте пізніше."
        ) from exc
