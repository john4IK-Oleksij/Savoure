from collections.abc import Callable
from functools import wraps
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, JsonResponse

from core.models import SecurityAuditLog


def get_client_ip(request: HttpRequest) -> str:
    return (request.META.get("REMOTE_ADDR") or "unknown").strip()[:45]


def rate_limit(
    scope: str,
    *,
    limit: int,
    window_seconds: int = 60,
    methods: tuple[str, ...] = ("POST",),
) -> Callable[[Callable[..., HttpResponse]], Callable[..., HttpResponse]]:
    """
    Cache-backed per-IP rate limiter for authentication and public state-changing endpoints.
    Returns HTTP 429 Too Many Requests (JSON for AJAX, plain/HTML otherwise) with Retry-After.
    """

    def decorator(view_func: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
        @wraps(view_func)
        def _wrapped(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            if not getattr(settings, "SAVOURE_RATELIMIT_ENABLED", True):
                return view_func(request, *args, **kwargs)
            if request.method not in methods:
                return view_func(request, *args, **kwargs)

            ip = get_client_ip(request)
            cache_key = f"savoure:rl:{scope}:{ip}"
            added = cache.add(cache_key, 1, timeout=window_seconds)
            if added:
                count = 1
            else:
                try:
                    count = cache.incr(cache_key)
                except ValueError:
                    cache.set(cache_key, 1, timeout=window_seconds)
                    count = 1

            if count > limit:
                SecurityAuditLog.objects.create(
                    actor=request.user if request.user.is_authenticated else None,
                    action="rate_limit_exceeded",
                    ip_address=None if ip == "unknown" else ip,
                    details={
                        "scope": scope,
                        "path": request.path[:200],
                        "limit": limit,
                        "window_seconds": window_seconds,
                    },
                )
                is_ajax = (
                    request.headers.get("X-Requested-With") == "XMLHttpRequest"
                    or "application/json" in request.headers.get("Accept", "")
                )
                msg = "Забагато запитів. Будь ласка, спробуйте ще раз через хвилину."
                if is_ajax:
                    resp: HttpResponse = JsonResponse(
                        {"status": "error", "message": msg},
                        status=429,
                    )
                else:
                    resp = HttpResponse(msg, status=429, content_type="text/plain; charset=utf-8")
                resp["Retry-After"] = str(window_seconds)
                return resp

            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
