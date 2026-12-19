from typing import Any

from django.db.models import Q
from django.http import HttpRequest

from core.models import StaffMessage, StaffMessageRead, SystemErrorLog, UserProfile
from reservations.models import ContactMessage, Reservation
from reservations.services import expire_stale_reservations

ALL_STAFF_ROLES: frozenset[str] = UserProfile.BACKSTAGE_ROLES | UserProfile.STAFF_PORTAL_ROLES
CONTACT_HANDLER_ROLES: frozenset[str] = frozenset(
    {UserProfile.Role.SUPERADMIN, UserProfile.Role.TECH_ADMIN, UserProfile.Role.MANAGER}
)


def get_unread_staff_count(user: Any) -> int:
    if (
        not user
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
    ):
        return 0
    profile: UserProfile | None = getattr(user, "profile", None)
    if profile is None or profile.is_blocked or profile.role not in ALL_STAFF_ROLES:
        return 0

    visible_qs = StaffMessage.objects.filter(
        Q(recipient=user) | Q(recipient__isnull=True)
    ).exclude(sender=user)
    read_ids = StaffMessageRead.objects.filter(user=user).values_list("message_id", flat=True)
    return visible_qs.exclude(pk__in=read_ids).count()


def get_unprocessed_contacts_count(user: Any) -> int:
    if (
        not user
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
    ):
        return 0
    profile: UserProfile | None = getattr(user, "profile", None)
    if profile is None or profile.is_blocked or profile.role not in CONTACT_HANDLER_ROLES:
        return 0
    return ContactMessage.objects.filter(is_processed=False).count()


def get_backstage_badges(request: HttpRequest) -> dict[str, int]:
    if not request.path.startswith("/backstage/"):
        return {}
    user = getattr(request, "user", None)
    if (
        not user
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
        or not getattr(user, "is_staff", False)
    ):
        return {}
    profile: UserProfile | None = getattr(user, "profile", None)
    if profile is None or profile.is_blocked or profile.role not in UserProfile.BACKSTAGE_ROLES:
        return {}
    expire_stale_reservations()
    return {
        "/backstage/reservations/reservation/": Reservation.objects.filter(
            status__in=(
                Reservation.Status.AWAITING_CONFIRMATION,
                Reservation.Status.PENDING,
            )
        ).count(),
        "/backstage/reservations/contactmessage/": ContactMessage.objects.filter(
            is_processed=False
        ).count(),
        "/backstage/core/systemerrorlog/": SystemErrorLog.objects.filter(
            status=SystemErrorLog.Status.NEW
        ).count(),
    }


def staff_unread_context(request: HttpRequest) -> dict[str, Any]:
    user = getattr(request, "user", None)
    chat_unread = get_unread_staff_count(user)
    contacts_unread = get_unprocessed_contacts_count(user)
    return {
        "staff_unread_count": chat_unread,
        "unprocessed_contacts_count": contacts_unread,
        "total_staff_alerts": chat_unread + contacts_unread,
        "backstage_badges": get_backstage_badges(request),
    }
