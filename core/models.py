from typing import Any

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.utils.translation import gettext_lazy as _


class UserProfile(models.Model):
    class Role(models.TextChoices):
        SUPERADMIN = "superadmin", "Власник"
        TECH_ADMIN = "tech_admin", "Техадмін"
        MANAGER = "manager", "Менеджер-адміністратор"
        CHEF = "chef", "Шеф-кухар"
        SOUS_CHEF = "sous_chef", "Су-шеф"
        CONTENT_MANAGER = "content_manager", "Контент-менеджер"
        GUEST = "guest", "Гість"

    BACKSTAGE_ROLES: frozenset[str] = frozenset({Role.SUPERADMIN, Role.TECH_ADMIN})
    STAFF_PORTAL_ROLES: frozenset[str] = frozenset(
        {Role.MANAGER, Role.CHEF, Role.SOUS_CHEF, Role.CONTENT_MANAGER}
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
        verbose_name="Користувач",
    )
    role = models.CharField(
        "Роль у системі",
        max_length=32,
        choices=Role.choices,
        default=Role.GUEST,
    )
    phone = models.CharField("Номер телефону", max_length=30, blank=True)
    is_blocked = models.BooleanField("Заблоковано (Soft Lock)", default=False)
    blocked_reason = models.CharField("Причина блокування", max_length=255, blank=True)
    appointed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointed_profiles",
        verbose_name="Призначено ким",
    )
    created_at = models.DateTimeField("Створено", auto_now_add=True)
    updated_at = models.DateTimeField("Оновлено", auto_now=True)

    class Meta:
        verbose_name = _("role profile")
        verbose_name_plural = _("role profiles")
        ordering = ("role", "user__username")
        constraints = (
            models.UniqueConstraint(
                fields=("role",),
                condition=models.Q(role="superadmin", is_blocked=False),
                name="unique_active_unblocked_superadmin",
            ),
        )

    def __str__(self) -> str:
        return f"{self.user} ({self.get_role_display()})"

    @property
    def is_backstage_role(self) -> bool:
        return self.role in self.BACKSTAGE_ROLES

    @property
    def is_staff_portal_role(self) -> bool:
        return self.role in self.STAFF_PORTAL_ROLES


class SystemErrorLog(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "Нова"
        INVESTIGATING = "investigating", "В роботі"
        RESOLVED = "resolved", "Вирішено"

    timestamp = models.DateTimeField("Дата та час", auto_now_add=True, db_index=True)
    error_code = models.CharField("Код помилки", max_length=32, db_index=True)
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_errors",
        verbose_name="Хто викликав",
    )
    triggered_by_role = models.CharField("Роль", max_length=32, blank=True)
    ip_address = models.GenericIPAddressField("IP-адреса", null=True, blank=True)
    method = models.CharField("HTTP-метод", max_length=10, blank=True)
    path = models.CharField("URL-шлях", max_length=500, blank=True)
    summary = models.CharField("Короткий опис", max_length=255)
    traceback = models.TextField("Технічний traceback", blank=True)
    status = models.CharField(
        "Статус",
        max_length=20,
        choices=Status.choices,
        default=Status.NEW,
        db_index=True,
    )

    class Meta:
        verbose_name = _("system error")
        verbose_name_plural = _("system error log")
        ordering = ("-timestamp",)

    def __str__(self) -> str:
        return f"[{self.error_code}] {self.summary} ({self.timestamp:%d.%m.%Y %H:%M})"


class SecurityAuditLog(models.Model):
    timestamp = models.DateTimeField("Дата та час", auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
        verbose_name="Виконавець",
    )
    action = models.CharField("Дія", max_length=100, db_index=True)
    target_model = models.CharField("Модель", max_length=64, blank=True)
    target_id = models.CharField("ID об'єкта", max_length=64, blank=True)
    ip_address = models.GenericIPAddressField("IP-адреса", null=True, blank=True)
    details: Any = models.JSONField("Деталі", default=dict, blank=True)

    class Meta:
        verbose_name = _("security audit entry")
        verbose_name_plural = _("security audit log")
        ordering = ("-timestamp",)

    def __str__(self) -> str:
        actor_str = str(self.actor) if self.actor else "System/Anonymous"
        return f"{self.action} by {actor_str} ({self.timestamp:%d.%m.%Y %H:%M})"


class StaffMessage(models.Model):
    """Internal staff chat message (direct to a colleague or broadcast when recipient is NULL)."""

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_staff_messages",
        verbose_name="Відправник",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="received_staff_messages",
        verbose_name="Отримувач (порожньо = для всього персоналу)",
    )
    subject = models.CharField("Тема", max_length=200, blank=True)
    body = models.TextField("Повідомлення")
    created_at = models.DateTimeField("Надіслано", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = _("staff message")
        verbose_name_plural = _("staff chat")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        target = str(self.recipient) if self.recipient else "Увесь персонал"
        return f"{self.sender} → {target}: {self.subject or self.body[:40]}"


class StaffMessageRead(models.Model):
    message = models.ForeignKey(
        StaffMessage,
        on_delete=models.CASCADE,
        related_name="reads",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="read_staff_messages",
    )
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("message", "user"),
                name="unique_staff_message_read",
            ),
        )


class SuperadminHandover(models.Model):
    """
    Auditable, multi-step ownership transfer from the current Superadmin to an eligible recipient.
    Enforces explicit recipient acceptance, password re-authentication, and atomic role swap.
    """

    class Status(models.TextChoices):
        PENDING_ACCEPTANCE = "pending_acceptance", "Очікує згоди отримувача"
        ACCEPTED = "accepted", "Прийнято отримувачем (очікує фінального підтвердження)"
        COMPLETED = "completed", "Завершено"
        CANCELLED = "cancelled", "Скасовано"
        EXPIRED = "expired", "Прострочено"

    OUTGOING_ROLE_CHOICES: tuple[tuple[str, str], ...] = (
        (UserProfile.Role.TECH_ADMIN, UserProfile.Role.TECH_ADMIN.label),
        (UserProfile.Role.MANAGER, UserProfile.Role.MANAGER.label),
        (UserProfile.Role.GUEST, UserProfile.Role.GUEST.label),
    )

    initiator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="initiated_handovers",
        verbose_name="Поточний Superadmin",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_handovers",
        verbose_name="Отримувач прав",
    )
    outgoing_role = models.CharField(
        "Нова роль попереднього власника",
        max_length=32,
        choices=OUTGOING_ROLE_CHOICES,
        default=UserProfile.Role.TECH_ADMIN,
    )
    status = models.CharField(
        "Статус передачі",
        max_length=32,
        choices=Status.choices,
        default=Status.PENDING_ACCEPTANCE,
        db_index=True,
    )
    expires_at = models.DateTimeField("Дійсно до")
    accepted_at = models.DateTimeField("Прийнято о", null=True, blank=True)
    completed_at = models.DateTimeField("Завершено о", null=True, blank=True)
    created_at = models.DateTimeField("Створено", auto_now_add=True)

    class Meta:
        verbose_name = _("Superadmin handover")
        verbose_name_plural = _("Superadmin handovers")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"Handover {self.initiator} → {self.recipient} ({self.get_status_display()})"


class ManagerUser(User):
    class Meta:
        proxy = True
        verbose_name = _("manager")
        verbose_name_plural = _("Managers")


class ChefUser(User):
    class Meta:
        proxy = True
        verbose_name = _("chef")
        verbose_name_plural = _("Chefs")


class ContentManagerUser(User):
    class Meta:
        proxy = True
        verbose_name = _("content manager")
        verbose_name_plural = _("Content Managers")


class GuestUser(User):
    class Meta:
        proxy = True
        verbose_name = _("guest")
        verbose_name_plural = _("Guests")
