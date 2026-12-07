from typing import Any

from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    class Role(models.TextChoices):
        SUPERADMIN = "superadmin", "Superadmin (Власник)"
        TECH_ADMIN = "tech_admin", "Tech-Admin (Техадмін)"
        MANAGER = "manager", "Manager-Admin (Менеджер-адміністратор)"
        CHEF = "chef", "Chef (Шеф-кухар)"
        SOUS_CHEF = "sous_chef", "Sous-Chef (Су-шеф)"
        CONTENT_MANAGER = "content_manager", "Content Manager (Контент-менеджер)"
        GUEST = "guest", "Guest (Гість)"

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
        verbose_name = "профіль ролі"
        verbose_name_plural = "профілі ролей"
        ordering = ("role", "user__username")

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
        verbose_name = "системна помилка"
        verbose_name_plural = "журнал системних помилок"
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
        verbose_name = "запис аудиту безпеки"
        verbose_name_plural = "журнал аудиту безпеки"
        ordering = ("-timestamp",)

    def __str__(self) -> str:
        actor_str = str(self.actor) if self.actor else "System/Anonymous"
        return f"{self.action} by {actor_str} ({self.timestamp:%d.%m.%Y %H:%M})"
