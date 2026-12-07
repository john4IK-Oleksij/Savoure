from collections.abc import Callable
from functools import wraps
from typing import Any

from django.contrib import messages
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect

from core.models import SecurityAuditLog, UserProfile


def role_required(
    *allowed_roles: str,
) -> Callable[[Callable[..., HttpResponse]], Callable[..., HttpResponse]]:
    """
    Enforce authentication, non-blocked Soft Lock status, and strict RBAC role membership.
    Logs unauthorized attempts to SecurityAuditLog.
    """

    def decorator(view_func: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
        @wraps(view_func)
        def _wrapped(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            user = request.user
            if not user.is_authenticated:
                return redirect("core:staff_login")

            profile: UserProfile | None = getattr(user, "profile", None)
            if profile is None or profile.is_blocked or not user.is_active:
                SecurityAuditLog.objects.create(
                    actor=user,
                    action="blocked_access_attempt",
                    ip_address=request.META.get("REMOTE_ADDR"),
                    details={"path": request.path},
                )
                logout(request)
                messages.error(
                    request,
                    "Ваш акаунт заблоковано або деактивовано. Зверніться до адміністратора.",
                )
                return redirect("core:staff_login")

            if profile.role not in allowed_roles:
                SecurityAuditLog.objects.create(
                    actor=user,
                    action="unauthorized_role_access",
                    ip_address=request.META.get("REMOTE_ADDR"),
                    details={
                        "path": request.path,
                        "role": profile.role,
                        "required": list(allowed_roles),
                    },
                )
                messages.error(request, "У вас немає прав доступу до цього розділу.")
                return redirect("core:home")

            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
