from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.admin import (
    _actor_is_superadmin,
    _get_tech_admin_permissions,
    _revoke_user_sessions,
)
from core.models import SecurityAuditLog, SuperadminHandover, UserProfile

User = get_user_model()
HANDOVER_TTL = timedelta(hours=24)
ALLOWED_OUTGOING_ROLES: frozenset[str] = frozenset(
    {
        UserProfile.Role.TECH_ADMIN,
        UserProfile.Role.MANAGER,
        UserProfile.Role.GUEST,
    }
)


def _expire_stale_handovers() -> None:
    now = datetime.now(dt_timezone.utc)
    SuperadminHandover.objects.filter(
        status__in=(
            SuperadminHandover.Status.PENDING_ACCEPTANCE,
            SuperadminHandover.Status.ACCEPTED,
        ),
        expires_at__lte=now,
    ).update(status=SuperadminHandover.Status.EXPIRED)


def _is_eligible_active_user(user: object) -> bool:
    if not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return False
    profile = getattr(user, "profile", None)
    return bool(profile is not None and not profile.is_blocked)


def superadmin_handover_dashboard(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return redirect("core:staff_login")

    _expire_stale_handovers()
    is_superadmin = _actor_is_superadmin(request.user)
    incoming = (
        SuperadminHandover.objects.select_related("initiator", "recipient")
        .filter(
            recipient=request.user,
            status__in=(
                SuperadminHandover.Status.PENDING_ACCEPTANCE,
                SuperadminHandover.Status.ACCEPTED,
            ),
        )
        .first()
        if _is_eligible_active_user(request.user)
        else None
    )

    if not is_superadmin and incoming is None:
        SecurityAuditLog.objects.create(
            actor=request.user,
            action="superadmin_handover_access_denied",
            ip_address=request.META.get("REMOTE_ADDR"),
            details={"path": request.path},
        )
        raise PermissionDenied("Доступ до передачі прав Superadmin дозволено лише власнику.")

    active_handover = (
        SuperadminHandover.objects.select_related("initiator", "recipient")
        .filter(
            initiator=request.user,
            status__in=(
                SuperadminHandover.Status.PENDING_ACCEPTANCE,
                SuperadminHandover.Status.ACCEPTED,
            ),
        )
        .first()
        if is_superadmin
        else incoming
    )
    eligible_recipients = (
        UserProfile.objects.select_related("user")
        .filter(is_blocked=False, user__is_active=True)
        .exclude(user=request.user)
        .exclude(role=UserProfile.Role.SUPERADMIN)
        .order_by("role", "user__username")
        if is_superadmin
        else UserProfile.objects.none()
    )

    return render(
        request,
        "staff/superadmin_handover.html",
        {
            "is_superadmin": is_superadmin,
            "active_handover": active_handover,
            "eligible_recipients": eligible_recipients,
            "outgoing_role_choices": SuperadminHandover.OUTGOING_ROLE_CHOICES,
        },
    )


@require_POST
def superadmin_handover_initiate(request: HttpRequest) -> HttpResponse:
    if not _actor_is_superadmin(request.user):
        SecurityAuditLog.objects.create(
            actor=request.user if request.user.is_authenticated else None,
            action="superadmin_handover_initiate_denied",
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        raise PermissionDenied("Тільки чинний Superadmin може ініціювати передачу прав.")

    _expire_stale_handovers()
    recipient_raw = request.POST.get("recipient_id", "").strip()
    outgoing_role = request.POST.get("outgoing_role", UserProfile.Role.TECH_ADMIN).strip()
    current_password = request.POST.get("current_password", "")

    if not request.user.check_password(current_password):
        SecurityAuditLog.objects.create(
            actor=request.user,
            action="superadmin_handover_reauth_failed",
            ip_address=request.META.get("REMOTE_ADDR"),
            details={"step": "initiate"},
        )
        messages.error(request, "Невірний поточний пароль. Передачу не ініційовано.")
        return redirect("core:superadmin_handover")

    if outgoing_role not in ALLOWED_OUTGOING_ROLES:
        messages.error(request, "Оберіть коректну нову роль для попереднього власника.")
        return redirect("core:superadmin_handover")

    try:
        recipient_pk = int(recipient_raw)
    except ValueError:
        messages.error(request, "Оберіть коректного отримувача прав.")
        return redirect("core:superadmin_handover")

    if recipient_pk == request.user.pk:
        messages.error(request, "Не можна передати права самому собі.")
        return redirect("core:superadmin_handover")

    recipient = (
        User.objects.select_related("profile")
        .filter(
            pk=recipient_pk,
            is_active=True,
            profile__is_blocked=False,
        )
        .exclude(profile__role=UserProfile.Role.SUPERADMIN)
        .first()
    )
    if recipient is None:
        messages.error(request, "Обраний користувач не може прийняти права Superadmin.")
        return redirect("core:superadmin_handover")

    now = datetime.now(dt_timezone.utc)
    with transaction.atomic():
        SuperadminHandover.objects.filter(
            initiator=request.user,
            status__in=(
                SuperadminHandover.Status.PENDING_ACCEPTANCE,
                SuperadminHandover.Status.ACCEPTED,
            ),
        ).update(status=SuperadminHandover.Status.CANCELLED)

        handover = SuperadminHandover.objects.create(
            initiator=request.user,
            recipient=recipient,
            outgoing_role=outgoing_role,
            status=SuperadminHandover.Status.PENDING_ACCEPTANCE,
            expires_at=now + HANDOVER_TTL,
        )

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="superadmin_handover_initiated",
        target_model="SuperadminHandover",
        target_id=str(handover.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
        details={
            "recipient_id": recipient.pk,
            "outgoing_role": outgoing_role,
        },
    )
    messages.success(
        request,
        f"Запит на передачу прав Superadmin для «{recipient.username}» створено. "
        "Очікується його явна згода.",
    )
    return redirect("core:superadmin_handover")


@require_POST
def superadmin_handover_accept(request: HttpRequest, pk: int) -> HttpResponse:
    if not _is_eligible_active_user(request.user):
        raise PermissionDenied("Недостатньо прав.")

    _expire_stale_handovers()
    current_password = request.POST.get("current_password", "")

    with transaction.atomic():
        handover = get_object_or_404(
            SuperadminHandover.objects.select_for_update().select_related("initiator", "recipient"),
            pk=pk,
        )
        if handover.recipient_id != request.user.pk:
            SecurityAuditLog.objects.create(
                actor=request.user,
                action="superadmin_handover_accept_denied",
                target_model="SuperadminHandover",
                target_id=str(handover.pk),
                ip_address=request.META.get("REMOTE_ADDR"),
            )
            raise PermissionDenied("Тільки призначений отримувач може прийняти передачу прав.")

        if handover.status != SuperadminHandover.Status.PENDING_ACCEPTANCE:
            messages.error(request, "Цей запит на передачу прав більше не активний.")
            return redirect("core:superadmin_handover")

        if not request.user.check_password(current_password):
            SecurityAuditLog.objects.create(
                actor=request.user,
                action="superadmin_handover_reauth_failed",
                target_model="SuperadminHandover",
                target_id=str(handover.pk),
                ip_address=request.META.get("REMOTE_ADDR"),
                details={"step": "accept"},
            )
            messages.error(request, "Невірний пароль. Згоду не підтверджено.")
            return redirect("core:superadmin_handover")

        now = datetime.now(dt_timezone.utc)
        handover.status = SuperadminHandover.Status.ACCEPTED
        handover.accepted_at = now
        handover.save(update_fields=["status", "accepted_at"])

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="superadmin_handover_accepted",
        target_model="SuperadminHandover",
        target_id=str(handover.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
        details={"initiator_id": handover.initiator_id},
    )
    messages.success(
        request,
        "Ви підтвердили згоду прийняти права Superadmin. "
        "Очікується фінальне підтвердження чинного власника.",
    )
    return redirect("core:superadmin_handover")


@require_POST
def superadmin_handover_confirm(request: HttpRequest, pk: int) -> HttpResponse:
    if not _actor_is_superadmin(request.user):
        SecurityAuditLog.objects.create(
            actor=request.user if request.user.is_authenticated else None,
            action="superadmin_handover_confirm_denied",
            target_model="SuperadminHandover",
            target_id=str(pk),
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        raise PermissionDenied("Тільки чинний Superadmin може завершити передачу прав.")

    _expire_stale_handovers()
    current_password = request.POST.get("current_password", "")
    confirm_flag = request.POST.get("confirm_transfer", "").strip().lower()

    if confirm_flag != "yes":
        messages.error(request, "Потрібне явне підтвердження передачі прав.")
        return redirect("core:superadmin_handover")

    if not request.user.check_password(current_password):
        SecurityAuditLog.objects.create(
            actor=request.user,
            action="superadmin_handover_reauth_failed",
            target_model="SuperadminHandover",
            target_id=str(pk),
            ip_address=request.META.get("REMOTE_ADDR"),
            details={"step": "confirm"},
        )
        messages.error(request, "Невірний поточний пароль. Передачу скасовано.")
        return redirect("core:superadmin_handover")

    with transaction.atomic():
        handover = get_object_or_404(
            SuperadminHandover.objects.select_for_update().select_related("initiator", "recipient"),
            pk=pk,
        )
        if handover.initiator_id != request.user.pk:
            raise PermissionDenied("Ви не є ініціатором цієї передачі.")

        if handover.status != SuperadminHandover.Status.ACCEPTED:
            messages.error(
                request,
                "Передачу можна завершити лише після явної згоди отримувача.",
            )
            return redirect("core:superadmin_handover")

        initiator_profile = UserProfile.objects.select_for_update().get(user=handover.initiator)
        recipient_profile = UserProfile.objects.select_for_update().get(user=handover.recipient)
        recipient_user = handover.recipient
        initiator_user = handover.initiator

        if not recipient_user.is_active or recipient_profile.is_blocked:
            messages.error(request, "Отримувач наразі неактивний або заблокований.")
            return redirect("core:superadmin_handover")

        # Step A: Demote outgoing Superadmin first so DB unique_active_unblocked_superadmin holds
        outgoing_role = handover.outgoing_role
        initiator_profile.role = outgoing_role
        initiator_profile.save(update_fields=["role", "updated_at"])

        initiator_user.is_superuser = False
        initiator_user.is_staff = outgoing_role in UserProfile.BACKSTAGE_ROLES
        initiator_user.save(update_fields=["is_staff", "is_superuser"])
        initiator_user.groups.clear()
        if outgoing_role == UserProfile.Role.TECH_ADMIN:
            initiator_user.user_permissions.set(_get_tech_admin_permissions())
        else:
            initiator_user.user_permissions.clear()

        # Step B: Atomically promote recipient to Superadmin
        recipient_profile.role = UserProfile.Role.SUPERADMIN
        recipient_profile.save(update_fields=["role", "updated_at"])

        recipient_user.is_staff = True
        recipient_user.is_superuser = True
        recipient_user.save(update_fields=["is_staff", "is_superuser"])
        recipient_user.groups.clear()
        recipient_user.user_permissions.clear()

        now = datetime.now(dt_timezone.utc)
        handover.status = SuperadminHandover.Status.COMPLETED
        handover.completed_at = now
        handover.save(update_fields=["status", "completed_at"])

        # Revoke other sessions for both accounts
        _revoke_user_sessions(
            initiator_user.pk,
            exclude_session_key=request.session.session_key,
        )
        _revoke_user_sessions(recipient_user.pk)

        SecurityAuditLog.objects.create(
            actor=initiator_user,
            action="superadmin_handover_completed",
            target_model="SuperadminHandover",
            target_id=str(handover.pk),
            ip_address=request.META.get("REMOTE_ADDR"),
            details={
                "initiator_id": initiator_user.pk,
                "recipient_id": recipient_user.pk,
                "outgoing_role": outgoing_role,
                "outcome": "completed",
            },
        )

    messages.success(
        request,
        f"Права Superadmin успішно передано користувачу «{recipient_user.username}». "
        f"Ваша нова роль: {initiator_profile.get_role_display()}.",
    )
    return redirect("core:home")


@require_POST
def superadmin_handover_cancel(request: HttpRequest, pk: int) -> HttpResponse:
    if not request.user.is_authenticated:
        return redirect("core:staff_login")

    with transaction.atomic():
        handover = get_object_or_404(SuperadminHandover.objects.select_for_update(), pk=pk)
        if request.user.pk not in (handover.initiator_id, handover.recipient_id):
            raise PermissionDenied("Ви не можете скасувати цю передачу прав.")
        if handover.status in (
            SuperadminHandover.Status.PENDING_ACCEPTANCE,
            SuperadminHandover.Status.ACCEPTED,
        ):
            handover.status = SuperadminHandover.Status.CANCELLED
            handover.save(update_fields=["status"])
            SecurityAuditLog.objects.create(
                actor=request.user,
                action="superadmin_handover_cancelled",
                target_model="SuperadminHandover",
                target_id=str(handover.pk),
                ip_address=request.META.get("REMOTE_ADDR"),
            )
            messages.success(request, "Запит на передачу прав Superadmin скасовано.")
    return redirect("core:home")
