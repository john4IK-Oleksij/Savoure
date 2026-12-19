from functools import reduce
from operator import or_
from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.actions import delete_selected as django_delete_selected
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import HttpRequest, HttpResponse
from django.utils.translation import gettext_lazy as _

from core.models import (
    ChefUser,
    ContentManagerUser,
    GuestUser,
    ManagerUser,
    SecurityAuditLog,
    SystemErrorLog,
    UserProfile,
)

User = get_user_model()

# Explicit allow-list for Tech-Admin permissions (spec-admin.md §3.8).
# Never use Permission.objects.all() so future permissions are not granted silently.
TECH_ADMIN_ALLOWED_PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("auth", "view_user"),
    ("auth", "add_user"),
    ("auth", "change_user"),
    ("auth", "delete_user"),
    ("core", "view_userprofile"),
    ("core", "add_userprofile"),
    ("core", "change_userprofile"),
    ("core", "delete_userprofile"),
    ("core", "view_systemerrorlog"),
    ("core", "change_systemerrorlog"),
    ("core", "view_securityauditlog"),
    ("blog", "view_aboutpagecontent"),
    ("blog", "add_aboutpagecontent"),
    ("blog", "change_aboutpagecontent"),
    ("blog", "delete_aboutpagecontent"),
    ("blog", "view_blogpost"),
    ("blog", "add_blogpost"),
    ("blog", "change_blogpost"),
    ("blog", "delete_blogpost"),
    ("menu", "view_category"),
    ("menu", "add_category"),
    ("menu", "change_category"),
    ("menu", "delete_category"),
    ("menu", "view_dish"),
    ("menu", "add_dish"),
    ("menu", "change_dish"),
    ("menu", "delete_dish"),
    ("menu", "view_tag"),
    ("menu", "add_tag"),
    ("menu", "change_tag"),
    ("menu", "delete_tag"),
    ("reservations", "view_contactmessage"),
    ("reservations", "add_contactmessage"),
    ("reservations", "change_contactmessage"),
    ("reservations", "delete_contactmessage"),
    ("reservations", "view_newslettersubscriber"),
    ("reservations", "add_newslettersubscriber"),
    ("reservations", "change_newslettersubscriber"),
    ("reservations", "delete_newslettersubscriber"),
    ("reservations", "view_reservation"),
    ("reservations", "add_reservation"),
    ("reservations", "change_reservation"),
)


def _get_tech_admin_permissions() -> QuerySet[Permission]:
    query = reduce(
        or_,
        (
            Q(content_type__app_label=app_label, codename=codename)
            for app_label, codename in TECH_ADMIN_ALLOWED_PERMISSIONS
        ),
    )
    return Permission.objects.filter(query)


def _is_protected_superadmin(user: Any) -> bool:
    if user is None or not getattr(user, "is_authenticated", True):
        return False
    profile = getattr(user, "profile", None)
    return bool(
        (profile is not None and profile.role == UserProfile.Role.SUPERADMIN)
        or getattr(user, "is_superuser", False)
    )


def _actor_is_superadmin(user: Any) -> bool:
    if user is None or not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    profile = getattr(user, "profile", None)
    if profile is None or profile.is_blocked:
        return False
    return bool(profile.role == UserProfile.Role.SUPERADMIN)


def _has_backstage_access(request: HttpRequest) -> bool:
    user = request.user
    if not user.is_active or not user.is_authenticated or not user.is_staff:
        return False
    profile = getattr(user, "profile", None)
    if profile is None or profile.is_blocked:
        return False
    if profile.role == UserProfile.Role.SUPERADMIN:
        return bool(user.is_superuser)
    return bool(profile.role == UserProfile.Role.TECH_ADMIN and not user.is_superuser)


def _revoke_user_sessions(
    user_id: int,
    *,
    exclude_session_key: str | None = None,
) -> None:
    from django.contrib.sessions.models import Session
    from django.utils import timezone

    target_id = str(user_id)
    for session in Session.objects.filter(expire_date__gte=timezone.now()):
        if exclude_session_key and session.session_key == exclude_session_key:
            continue
        if session.get_decoded().get("_auth_user_id") == target_id:
            session.delete()


admin.site.has_permission = _has_backstage_access  # type: ignore[method-assign]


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
    Enforces self-protection (cannot delete, deactivate, block, or demote yourself),
    protects Superadmin from Tech-Admin, enforces single active Superadmin,
    and keeps operational staff (Manager, Chef, Sous-Chef, Content Manager) out of /backstage/.
    """

    inlines = (UserProfileInline,)
    actions = ("delete_selected",)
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

    @admin.display(description=_("Role"), ordering="profile__role")
    def get_role(self, obj: Any) -> str:
        profile = getattr(obj, "profile", None)
        return str(profile.get_role_display()) if profile else "—"

    @admin.display(description="Soft Lock", boolean=True, ordering="profile__is_blocked")
    def get_is_blocked(self, obj: Any) -> bool:
        profile = getattr(obj, "profile", None)
        return bool(profile.is_blocked) if profile else False

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: Any | None = None,
    ) -> bool:
        if (
            obj is not None
            and _is_protected_superadmin(obj)
            and not _actor_is_superadmin(request.user)
        ):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: Any | None = None,
    ) -> bool:
        # Self-protection: Superadmin and Tech-Admin cannot delete themselves
        if obj is not None and request.user.pk == obj.pk:
            return False
        # Superadmin account cannot be deleted through Backstage
        if obj is not None and _is_protected_superadmin(obj):
            return False
        return super().has_delete_permission(request, obj)

    def user_change_password(
        self,
        request: HttpRequest,
        id: str,
        form_url: str = "",
    ) -> HttpResponse:
        target = self.get_object(request, id)
        if (
            target is not None
            and _is_protected_superadmin(target)
            and not _actor_is_superadmin(request.user)
        ):
            SecurityAuditLog.objects.create(
                actor=request.user if request.user.is_authenticated else None,
                action="backstage_superadmin_password_denied",
                target_model="auth.User",
                target_id=str(target.pk),
                ip_address=request.META.get("REMOTE_ADDR"),
                details={"reason": "tech_admin_cannot_change_superadmin_password"},
            )
            raise PermissionDenied("Tech-Admin не має права змінювати пароль Superadmin.")
        response = super().user_change_password(request, id, form_url=form_url)
        if request.method == "POST" and response.status_code == 302 and target is not None:
            exclude_key = (
                request.session.session_key if target.pk == request.user.pk else None
            )
            _revoke_user_sessions(target.pk, exclude_session_key=exclude_key)
        return response

    @admin.action(permissions=["delete"], description=_("Delete selected users"))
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
        if queryset.filter(
            Q(is_superuser=True) | Q(profile__role=UserProfile.Role.SUPERADMIN)
        ).exists():
            SecurityAuditLog.objects.create(
                actor=request.user if request.user.is_authenticated else None,
                action="backstage_superadmin_delete_denied",
                target_model="auth.User",
                target_id="bulk",
                ip_address=request.META.get("REMOTE_ADDR"),
                details={"reason": "superadmin_protected_from_bulk_delete"},
            )
            self.message_user(
                request,
                "Видалення скасовано: акаунт Superadmin захищено від видалення.",
                level=messages.ERROR,
            )
            return None
        target_ids = list(queryset.values_list("pk", flat=True))
        response = django_delete_selected(self, request, queryset)
        if request.POST.get("post") and target_ids:
            SecurityAuditLog.objects.create(
                actor=request.user if request.user.is_authenticated else None,
                action="backstage_users_bulk_deleted",
                target_model="auth.User",
                target_id="bulk",
                ip_address=request.META.get("REMOTE_ADDR"),
                details={"deleted_user_ids": target_ids, "count": len(target_ids)},
            )
        return response

    def changeform_view(
        self,
        request: HttpRequest,
        object_id: str | None = None,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        with transaction.atomic():
            return super().changeform_view(
                request,
                object_id=object_id,
                form_url=form_url,
                extra_context=extra_context,
            )

    def save_model(
        self,
        request: HttpRequest,
        obj: Any,
        form: Any,
        change: bool,
    ) -> None:
        prev_state: dict[str, Any] = {}
        if change and obj.pk is not None:
            existing = User.objects.select_related("profile").filter(pk=obj.pk).first()
            if existing is not None:
                existing_profile = getattr(existing, "profile", None)
                prev_state = {
                    "role": existing_profile.role if existing_profile else UserProfile.Role.GUEST,
                    "is_blocked": bool(existing_profile.is_blocked) if existing_profile else False,
                    "is_active": bool(existing.is_active),
                }
        request._savoure_prev_user_state = prev_state  # type: ignore[attr-defined]
        super().save_model(request, obj, form, change)

    def save_related(
        self,
        request: HttpRequest,
        form: Any,
        formsets: Any,
        change: bool,
    ) -> None:
        with transaction.atomic():
            super().save_related(request, form, formsets, change)
            user_obj = form.instance
            profile: UserProfile | None = getattr(user_obj, "profile", None)
            if profile is None:
                profile = UserProfile.objects.create(
                    user=user_obj,
                    role=UserProfile.Role.GUEST,
                )

            prev_state: dict[str, Any] = getattr(request, "_savoure_prev_user_state", {})
            prev_role: str = prev_state.get("role", UserProfile.Role.GUEST)
            prev_blocked: bool = bool(prev_state.get("is_blocked", False))
            prev_active: bool = bool(prev_state.get("is_active", True))

            needs_user_save = False
            needs_profile_save = False

            # Self-protection: cannot deactivate, block, or demote own account
            if user_obj.pk == request.user.pk:
                if not user_obj.is_active:
                    user_obj.is_active = True
                    needs_user_save = True
                    self.message_user(
                        request,
                        "Деактивацію власного акаунта заблоковано (self-protection).",
                        level=messages.WARNING,
                    )
                if profile.is_blocked:
                    profile.is_blocked = False
                    needs_profile_save = True
                    self.message_user(
                        request,
                        "Блокування власного акаунта заблоковано (self-protection).",
                        level=messages.WARNING,
                    )
                if (
                    prev_role == UserProfile.Role.SUPERADMIN
                    and profile.role != UserProfile.Role.SUPERADMIN
                ) or (
                    prev_role in UserProfile.BACKSTAGE_ROLES
                    and profile.role not in UserProfile.BACKSTAGE_ROLES
                ):
                    profile.role = prev_role
                    needs_profile_save = True
                    self.message_user(
                        request,
                        "Зниження власної ролі заблоковано (self-protection).",
                        level=messages.WARNING,
                    )

            # Tech-Admin cannot promote any user to Superadmin
            if (
                profile.role == UserProfile.Role.SUPERADMIN
                and not _actor_is_superadmin(request.user)
            ):
                profile.role = (
                    prev_role
                    if prev_role != UserProfile.Role.SUPERADMIN
                    else UserProfile.Role.GUEST
                )
                needs_profile_save = True
                SecurityAuditLog.objects.create(
                    actor=request.user if request.user.is_authenticated else None,
                    action="backstage_superadmin_promotion_denied",
                    target_model="auth.User",
                    target_id=str(user_obj.pk),
                    ip_address=request.META.get("REMOTE_ADDR"),
                    details={"attempted_role": UserProfile.Role.SUPERADMIN},
                )
                self.message_user(
                    request,
                    "Тільки Superadmin може керувати роллю Superadmin.",
                    level=messages.ERROR,
                )

            # Enforce single active Superadmin invariant (including profile-less superusers)
            if (
                profile.role == UserProfile.Role.SUPERADMIN
                and user_obj.is_active
                and not profile.is_blocked
            ):
                other_superadmin_exists = (
                    User.objects.select_for_update(of=("self",))
                    .filter(is_active=True)
                    .filter(
                        Q(is_superuser=True)
                        | Q(
                            profile__role=UserProfile.Role.SUPERADMIN,
                            profile__is_blocked=False,
                        )
                    )
                    .exclude(pk=user_obj.pk)
                    .values_list("pk", flat=True)
                    .first()
                ) is not None
                if other_superadmin_exists:
                    profile.role = (
                        prev_role
                        if prev_role != UserProfile.Role.SUPERADMIN
                        else UserProfile.Role.GUEST
                    )
                    needs_profile_save = True
                    SecurityAuditLog.objects.create(
                        actor=request.user if request.user.is_authenticated else None,
                        action="backstage_second_superadmin_blocked",
                        target_model="auth.User",
                        target_id=str(user_obj.pk),
                        ip_address=request.META.get("REMOTE_ADDR"),
                        details={"reason": "single_active_superadmin_invariant"},
                    )
                    self.message_user(
                        request,
                        "У системі може бути лише один активний Superadmin.",
                        level=messages.ERROR,
                    )

            # Inactive Superadmin must not occupy the active-owner unique slot
            if profile.role == UserProfile.Role.SUPERADMIN and not user_obj.is_active:
                if not profile.is_blocked:
                    profile.is_blocked = True
                    needs_profile_save = True

            if needs_profile_save:
                profile.save(update_fields=["role", "is_blocked", "updated_at"])

            # Synchronize /backstage/ access strictly with backstage roles
            should_be_staff = profile.role in UserProfile.BACKSTAGE_ROLES
            should_be_superuser = profile.role == UserProfile.Role.SUPERADMIN
            if (
                user_obj.is_staff != should_be_staff
                or user_obj.is_superuser != should_be_superuser
            ):
                user_obj.is_staff = should_be_staff
                user_obj.is_superuser = should_be_superuser
                needs_user_save = True

            if needs_user_save:
                user_obj.save(update_fields=["is_staff", "is_superuser", "is_active"])

            # Grant explicit allow-list permissions to Tech-Admin and clear Django Groups
            if profile.role == UserProfile.Role.TECH_ADMIN:
                user_obj.groups.clear()
                user_obj.user_permissions.set(_get_tech_admin_permissions())
            elif profile.role not in UserProfile.BACKSTAGE_ROLES:
                user_obj.groups.clear()
                user_obj.user_permissions.clear()

            # Revoke existing sessions on privilege / block / active state changes
            privilege_changed = (
                change
                and (
                    prev_role != profile.role
                    or prev_blocked != profile.is_blocked
                    or prev_active != user_obj.is_active
                )
            )
            if privilege_changed and user_obj.pk != request.user.pk:
                _revoke_user_sessions(user_obj.pk)

            # Audit privileged role / active / block state changes
            if (
                not change
                or prev_role != profile.role
                or prev_blocked != profile.is_blocked
                or prev_active != user_obj.is_active
            ):
                SecurityAuditLog.objects.create(
                    actor=request.user if request.user.is_authenticated else None,
                    action="backstage_user_role_or_status_updated",
                    target_model="auth.User",
                    target_id=str(user_obj.pk),
                    ip_address=request.META.get("REMOTE_ADDR"),
                    details={
                        "previous_role": prev_role if change else None,
                        "new_role": profile.role,
                        "previous_is_blocked": prev_blocked if change else None,
                        "new_is_blocked": profile.is_blocked,
                        "previous_is_active": prev_active if change else None,
                        "new_is_active": user_obj.is_active,
                    },
                )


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

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: SystemErrorLog | None = None,
    ) -> bool:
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


class _RoleFilteredUserAdmin(SavoureUserAdmin):
    role_filter_values: tuple[str, ...] = ()

    def get_queryset(self, request: HttpRequest) -> QuerySet[Any]:
        return super().get_queryset(request).filter(
            profile__role__in=self.role_filter_values
        )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False


@admin.register(ManagerUser)
class ManagerUserAdmin(_RoleFilteredUserAdmin):
    role_filter_values = (UserProfile.Role.MANAGER,)


@admin.register(ChefUser)
class ChefUserAdmin(_RoleFilteredUserAdmin):
    role_filter_values = (UserProfile.Role.CHEF, UserProfile.Role.SOUS_CHEF)


@admin.register(ContentManagerUser)
class ContentManagerUserAdmin(_RoleFilteredUserAdmin):
    role_filter_values = (UserProfile.Role.CONTENT_MANAGER,)


@admin.register(GuestUser)
class GuestUserAdmin(_RoleFilteredUserAdmin):
    role_filter_values = (UserProfile.Role.GUEST,)
