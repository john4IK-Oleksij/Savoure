from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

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
        response.setdefault("Content-Security-Policy", SAVOURE_CSP_HEADER)
        return response
