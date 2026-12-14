from typing import Any

from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _reconcile_tech_admin_permissions_post_migrate(sender: Any, **kwargs: Any) -> None:
    from core.admin import _get_tech_admin_permissions
    from core.models import UserProfile

    allowed_perms = list(_get_tech_admin_permissions())
    if not allowed_perms:
        return

    for profile in UserProfile.objects.select_related("user").filter(
        role=UserProfile.Role.TECH_ADMIN
    ):
        user = profile.user
        if not user.is_staff or user.is_superuser:
            user.is_staff = True
            user.is_superuser = False
            user.save(update_fields=["is_staff", "is_superuser"])
        user.groups.clear()
        user.user_permissions.set(allowed_perms)


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self) -> None:
        post_migrate.connect(_reconcile_tech_admin_permissions_post_migrate, sender=self)
