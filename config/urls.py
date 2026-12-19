"""
Main URL configuration for Savoure Restaurant.
Supports bilingual routing (default EN + /uk/ via i18n_patterns)
and logs 500 errors to SystemErrorLog for Tech-Admin without leaking tracebacks in production.
"""

import logging
import sys
import traceback

from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.contrib import admin
from django.http import HttpRequest, HttpResponse
from django.urls import include, path, re_path
from django.views.generic.base import RedirectView

from core.views import serve_media_with_fallback

error_logger = logging.getLogger("savoure.errors")

admin.site.site_header = "SAVOURE Backstage"
admin.site.site_title = "SAVOURE Backstage"
admin.site.index_title = "Панель керування рестораном"


def custom_server_error(request: HttpRequest) -> HttpResponse:
    exc_type, exc_val, exc_tb = sys.exc_info()
    tb_text = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
    summary = str(exc_val)[:255] if exc_val else "Internal Server Error"
    error_logger.error("500 error on %s: %s", request.path, summary)

    # Record incident in SystemErrorLog for Tech-Admin
    try:
        from django.db import connection

        from core.models import SystemErrorLog

        if connection.in_atomic_block and connection.needs_rollback:
            connection.set_rollback(False)
        elif connection.connection is not None and not connection.is_usable():
            connection.close()

        user = getattr(request, "user", None)
        is_auth = bool(user and getattr(user, "is_authenticated", False))
        profile = getattr(user, "profile", None) if is_auth else None
        role_label = profile.role if profile else ("authenticated" if is_auth else "guest")
        SystemErrorLog.objects.create(
            error_code="500",
            triggered_by=user if is_auth else None,
            triggered_by_role=role_label,
            ip_address=request.META.get("REMOTE_ADDR"),
            method=request.method or "",
            path=request.path[:500],
            summary=summary,
            traceback=tb_text,
        )
    except Exception:
        error_logger.exception("Failed to persist SystemErrorLog record.")

    if settings.DEBUG:
        return HttpResponse(
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<title>500 Error Details</title></head>"
            f"<body style='background:#0f172a;color:#f87171;font-family:monospace;padding:24px;'>"
            f"<h2 style='color:#f5d372;'>SAVOURE — Server Error (500)</h2>"
            f"<p style='color:#cbd5e1;'>Path: {request.path}</p>"
            f"<pre style='background:#1e293b;padding:16px;border-radius:8px;"
            f"overflow:auto;color:#fca5a5;'>{tb_text}</pre>"
            f"</body></html>",
            status=500,
            content_type="text/html; charset=utf-8",
        )

    return HttpResponse(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>500 — Savoure</title></head>"
        "<body style='background:#0f172a;color:#e2e8f0;font-family:sans-serif;"
        "padding:48px;text-align:center;'>"
        "<h1 style='color:#f4c73f;'>Savoure</h1>"
        "<p>An unexpected server error occurred. Our technical team has been notified.</p>"
        "<a href='/' style='color:#f4c73f;'>Return to Homepage</a>"
        "</body></html>",
        status=500,
        content_type="text/html; charset=utf-8",
    )


handler500 = custom_server_error

urlpatterns = [
    path("favicon.ico", RedirectView.as_view(url="/static/assets/img/favicon.ico", permanent=True)),
    path("i18n/", include("django.conf.urls.i18n")),
    path("backstage/", admin.site.urls),
    re_path(r"^media/(?P<path>.*)$", serve_media_with_fallback),
]

urlpatterns += i18n_patterns(
    path("", include("core.urls", namespace="core")),
    path("menu/", include("menu.urls", namespace="menu")),
    path("reservations/", include("reservations.urls", namespace="reservations")),
    path("news/", include("blog.urls", namespace="blog")),
    prefix_default_language=False,
)
