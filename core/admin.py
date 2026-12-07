from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.actions import delete_selected as django_delete_selected
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, Permission
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse

from core.models import SecurityAuditLog, SystemErrorLog, UserProfile

User = get_user_model()


class UserProfileInline(admin.StackedInline[UserProfile, Any]):
    model = UserProfile
    fk_name = "user"
    can_delete = False
    extra = 0
    fields = ("role", "phone", "is_blocked", "blocked_reason", "appointed_by")
    readonly_fields = ("appointed_by",)


class SavoureUserAdmin(BaseUserAdmin[Any]):
    """
    Backstage UserAdmin restricted to Superadmin & Tech-Admin.
    Enforces self-protection (cannot delete or deactivate yourself) and keeps
    operational staff (Manager, Chef, Sous-Chef, Content Manager) out of /backstage/.
    """

    inlines = (UserProfileInline,)
    list_display = (
        "username",
        "email",
        "get_role",
        "is_staff",
        "is_superuser",
        "is_active",
        "get_is_blocked",
    )
    list_filter = ("profile__role", "profile__is_blocked", "is_active", "is_superuser")
    search_fields = ("username", "email", "first_name", "last_name", "profile__phone")

    @admin.display(description="Роль", ordering="profile__role")
    def get_role(self, obj: Any) -> str:
        profile = getattr(obj, "profile", None)
        return str(profile.get_role_display()) if profile else "—"

    @admin.display(description="Soft Lock", boolean=True, ordering="profile__is_blocked")
    def get_is_blocked(self, obj: Any) -> bool:
        profile = getattr(obj, "profile", None)
        return bool(profile.is_blocked) if profile else False

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: Any | None = None,
    ) -> bool:
        # Self-protection: Superadmin and Tech-Admin cannot delete themselves
        if obj is not None and request.user.pk == obj.pk:
            return False
        return super().has_delete_permission(request, obj)

    @admin.action(permissions=["delete"], description="Видалити обраних користувачів")
    def delete_selected(
        self,
        request: HttpRequest,
        queryset: QuerySet[Any],
    ) -> HttpResponse | None:
        if queryset.filter(pk=request.user.pk).exists():
            self.message_user(
                request,
                "Видалення скасовано: ви не можете видалити власний акаунт (self-protection).",
                level=messages.ERROR,
            )
            return None
        return django_delete_selected(self, request, queryset)

    def save_related(
        self,
        request: HttpRequest,
        form: Any,
        formsets: Any,
        change: bool,
    ) -> None:
        super().save_related(request, form, formsets, change)
        user_obj = form.instance
        profile = getattr(user_obj, "profile", None)
        if profile is not None:
            # Synchronize /backstage/ access strictly with backstage roles
            should_be_staff = profile.role in UserProfile.BACKSTAGE_ROLES
            should_be_superuser = profile.role == UserProfile.Role.SUPERADMIN
            if user_obj.pk == request.user.pk and not user_obj.is_active:
                user_obj.is_active = True
                self.message_user(
                    request,
                    "Деактивацію власного акаунта заблоковано (self-protection).",
                    level=messages.WARNING,
                )
            if (
                user_obj.is_staff != should_be_staff
                or user_obj.is_superuser != should_be_superuser
            ):
                user_obj.is_staff = should_be_staff
                user_obj.is_superuser = should_be_superuser
                user_obj.save(update_fields=["is_staff", "is_superuser", "is_active"])

            # Grant full backstage permissions (including error & audit logs) to Tech-Admin
            if profile.role == UserProfile.Role.TECH_ADMIN:
                user_obj.user_permissions.set(Permission.objects.all())
            elif profile.role not in UserProfile.BACKSTAGE_ROLES:
                user_obj.user_permissions.clear()


@admin.register(SystemErrorLog)
class SystemErrorLogAdmin(admin.ModelAdmin[SystemErrorLog]):
    list_display = (
        "timestamp",
        "error_code",
        "status",
        "triggered_by",
        "triggered_by_role",
        "method",
        "path",
        "summary",
    )
    list_filter = ("status", "error_code", "triggered_by_role", "timestamp")
    search_fields = ("error_code", "summary", "path", "triggered_by__username", "ip_address")
    readonly_fields = (
        "timestamp",
        "error_code",
        "triggered_by",
        "triggered_by_role",
        "ip_address",
        "method",
        "path",
        "summary",
        "traceback",
    )
    list_editable = ("status",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False


@admin.register(SecurityAuditLog)
class SecurityAuditLogAdmin(admin.ModelAdmin[SecurityAuditLog]):
    list_display = ("timestamp", "action", "actor", "target_model", "target_id", "ip_address")
    list_filter = ("action", "target_model", "timestamp")
    search_fields = ("action", "actor__username", "target_model", "target_id", "ip_address")
    readonly_fields = (
        "timestamp",
        "actor",
        "action",
        "target_model",
        "target_id",
        "ip_address",
        "details",
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: SecurityAuditLog | None = None,
    ) -> bool:
        return False

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: SecurityAuditLog | None = None,
    ) -> bool:
        return False


# Remove legacy Group admin from /backstage/ — roles are managed via UserProfile
if admin.site.is_registered(Group):
    admin.site.unregister(Group)

if admin.site.is_registered(User):
    admin.site.unregister(User)

admin.site.register(User, SavoureUserAdmin)
