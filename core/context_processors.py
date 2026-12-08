from typing import Any

from django.db.models import Q
from django.http import HttpRequest

from core.models import StaffMessage, StaffMessageRead, UserProfile

ALL_STAFF_ROLES: frozenset[str] = UserProfile.BACKSTAGE_ROLES | UserProfile.STAFF_PORTAL_ROLES


def get_unread_staff_count(user: Any) -> int:
    if not user or not getattr(user, "is_authenticated", False):
        return 0
    profile: UserProfile | None = getattr(user, "profile", None)
    if profile is None or profile.is_blocked or profile.role not in ALL_STAFF_ROLES:
        return 0

    visible_qs = StaffMessage.objects.filter(
        Q(recipient=user) | Q(recipient__isnull=True)
    ).exclude(sender=user)
    read_ids = StaffMessageRead.objects.filter(user=user).values_list("message_id", flat=True)
    return visible_qs.exclude(pk__in=read_ids).count()


def staff_unread_context(request: HttpRequest) -> dict[str, Any]:
    count = get_unread_staff_count(getattr(request, "user", None))
    return {"staff_unread_count": count}
