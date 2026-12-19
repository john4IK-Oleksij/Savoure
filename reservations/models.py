import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class Reservation(models.Model):
    class Status(models.TextChoices):
        HOLD = "hold", "Утримання"
        AWAITING_CONFIRMATION = "awaiting_confirmation", "Очікує (email)"
        PENDING = "pending", "Очікує"
        CONFIRMED = "confirmed", "Підтверджено"
        CANCELLED = "cancelled", "Скасовано"
        EXPIRED = "expired", "Прострочено"
        COMPLETED = "completed", "Виконано"

    class Source(models.TextChoices):
        WEBSITE_GUEST = "website_guest", "Самостійне (сайт)"
        MANAGER_PHONE = "manager_phone", "Менеджер (телефон / зал)"

    class Occasion(models.TextChoices):
        NONE = "none", "Без приводу"
        WEDDING = "wedding", "Весілля"
        CELEBRATION = "celebration", "Урочистість"
        BIRTHDAY = "birthday", "День народження"
        ROMANCE = "romance", "Романтична вечеря"
        BUSINESS = "business", "Ділова зустріч"

    ACTIVE_STATUSES: tuple[str, ...] = (
        Status.HOLD,
        Status.AWAITING_CONFIRMATION,
        Status.PENDING,
        Status.CONFIRMED,
    )

    TABLE_CHOICES = tuple((i, str(i)) for i in range(1, 13))

    public_id = models.UUIDField(
        "Публічний ID",
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    idempotency_key = models.CharField(
        "Ключ ідемпотентності",
        max_length=64,
        unique=True,
        null=True,
        blank=True,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reservations",
        verbose_name="Зареєстрований гість",
    )
    source = models.CharField(
        "Джерело бронювання",
        max_length=20,
        choices=Source.choices,
        default=Source.WEBSITE_GUEST,
    )
    name = models.CharField("Ім'я гостя", max_length=150)
    email = models.EmailField("Email", blank=True)
    phone = models.CharField("Номер телефону", max_length=30, blank=True)
    date = models.DateField("Дата візиту", db_index=True)
    time = models.TimeField("Час візиту")
    guests = models.PositiveSmallIntegerField(
        "Кількість",
        default=2,
        validators=[MinValueValidator(1), MaxValueValidator(8)],
    )
    table_number = models.PositiveSmallIntegerField(
        "Стіл",
        choices=TABLE_CHOICES,
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        help_text="Оберіть столик на схемі або зі списку",
    )
    occasion = models.CharField(
        "Привід / Подія",
        max_length=20,
        choices=Occasion.choices,
        default=Occasion.NONE,
    )
    special_request = models.TextField("Особливі побажання", blank=True)
    status = models.CharField(
        "Статус",
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    expires_at = models.DateTimeField("Дійсне до", null=True, blank=True, db_index=True)
    email_verified_at = models.DateTimeField("Email підтверджено о", null=True, blank=True)
    confirmed_at = models.DateTimeField("Підтверджено о", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_reservations",
        verbose_name="Створено працівником",
    )

    created_at = models.DateTimeField("Створено", auto_now_add=True)
    updated_at = models.DateTimeField("Оновлено", auto_now=True)

    class Meta:
        verbose_name = _("reservation")
        verbose_name_plural = _("reservations")
        ordering = ("-date", "-time")
        constraints = (
            models.CheckConstraint(
                condition=Q(guests__gte=1) & Q(guests__lte=8),
                name="reservation_guests_between_1_and_8",
            ),
            models.CheckConstraint(
                condition=Q(table_number__isnull=True)
                | (Q(table_number__gte=1) & Q(table_number__lte=12)),
                name="reservation_table_between_1_and_12",
            ),
            models.UniqueConstraint(
                fields=("date", "time", "table_number"),
                condition=Q(
                    table_number__isnull=False,
                    status__in=("hold", "awaiting_confirmation", "pending", "confirmed"),
                ),
                name="unique_active_table_slot",
            ),
        )

    def clean(self) -> None:
        super().clean()
        has_email = bool((self.email or "").strip())
        has_phone = bool((self.phone or "").strip())
        if self.source == self.Source.WEBSITE_GUEST and not has_email:
            raise ValidationError(
                {"email": "Для самостійного бронювання через сайт Email є обов'язковим."}
            )
        if self.source == self.Source.MANAGER_PHONE and not (has_email or has_phone):
            raise ValidationError(
                {"phone": "Для бронювання менеджером вкажіть щонайменше телефон або Email."}
            )

    def __str__(self) -> str:
        table_str = f" [Стіл №{self.table_number}]" if self.table_number else ""
        status_str = self.get_status_display()
        return f"Бронь: {self.name}{table_str} — {self.date} {self.time} ({status_str})"


class EmailOutbox(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Очікує відправки"
        SENDING = "sending", "Відправляється"
        ACCEPTED = "accepted", "Прийнято провайдером"
        FAILED = "failed", "Помилка відправки"

    recipient_email = models.EmailField("Отримувач")
    subject = models.CharField("Тема", max_length=255)
    body_text = models.TextField("Текстове тіло")
    body_html = models.TextField("HTML-тіло", blank=True)
    status = models.CharField(
        "Статус",
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    attempts = models.PositiveSmallIntegerField("Спроб", default=0)
    last_error = models.TextField("Остання помилка", blank=True)
    created_at = models.DateTimeField("Створено", auto_now_add=True)
    sent_at = models.DateTimeField("Відправлено о", null=True, blank=True)

    class Meta:
        verbose_name = _("queued email")
        verbose_name_plural = _("email queue (EmailOutbox)")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"[{self.get_status_display()}] {self.recipient_email} — {self.subject}"


class ContactMessage(models.Model):
    name = models.CharField("Ім'я", max_length=150)
    email = models.EmailField("Email")
    phone = models.CharField("Номер телефону", max_length=30, blank=True)
    message = models.TextField("Повідомлення")
    is_processed = models.BooleanField("Опрацьовано", default=False)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="handled_contacts",
        verbose_name="Опрацював",
    )
    created_at = models.DateTimeField("Надіслано", auto_now_add=True)

    class Meta:
        verbose_name = _("contact message")
        verbose_name_plural = _("contact messages")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.name} ({self.email}) — {self.created_at.strftime('%d.%m.%Y %H:%M')}"


class NewsletterSubscriber(models.Model):
    email = models.EmailField("Email підписника", unique=True)
    unsubscribe_token = models.UUIDField(
        "Токен відписки",
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    is_active = models.BooleanField("Активна підписка", default=True)
    subscribed_at = models.DateTimeField("Дата підписки", auto_now_add=True)

    class Meta:
        verbose_name = _("newsletter subscriber")
        verbose_name_plural = _("newsletter subscribers")
        ordering = ("-subscribed_at",)

    def __str__(self) -> str:
        return self.email
