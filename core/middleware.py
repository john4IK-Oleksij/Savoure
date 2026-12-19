from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils import translation

from core.ratelimit import check_rate_limit

SAVOURE_CSP_HEADER = (
    "default-src 'self'; "
    "img-src 'self' data: https: blob:; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "script-src 'self' 'unsafe-inline' https://maps.googleapis.com https://maps.gstatic.com; "
    "connect-src 'self' https://maps.googleapis.com https://maps.gstatic.com; "
    "worker-src 'self' blob:; "
    "frame-src 'self' https://www.google.com https://maps.google.com; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


class SecurityHardeningMiddleware:
    """
    Adds defense-in-depth Content-Security-Policy headers and rate-limits
    POST /backstage/login/ attempts per IP.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # /backstage/ sits outside i18n_patterns(prefix_default_language=False),
        # so Django's LocaleMiddleware defaults it to LANGUAGE_CODE ('en') even
        # when the user explicitly switched language via /i18n/setlang/.
        # Honour the django_language cookie on /backstage/ so EN/UK switching works.
        backstage_lang: str | None = None
        if request.path.startswith("/backstage/"):
            cookie_lang = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME, "")
            supported = {code for code, _ in settings.LANGUAGES}
            if cookie_lang in supported:
                backstage_lang = cookie_lang
                translation.activate(backstage_lang)
                request.LANGUAGE_CODE = backstage_lang

        if request.method == "POST" and request.path.startswith("/backstage/login/"):
            blocked = check_rate_limit(
                request,
                "backstage_login",
                limit=5,
                window_seconds=60,
            )
            if blocked is not None:
                blocked.setdefault("Content-Security-Policy", SAVOURE_CSP_HEADER)
                return blocked

        response = self.get_response(request)
        if backstage_lang is not None:
            response.headers["Content-Language"] = backstage_lang
        response.setdefault("Content-Security-Policy", SAVOURE_CSP_HEADER)
        return response
