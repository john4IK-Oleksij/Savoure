from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.utils.html import format_html
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext_lazy as _

from reservations.models import ContactMessage, EmailOutbox, NewsletterSubscriber, Reservation
from reservations.services import expire_stale_reservations

_EIFFEL_ICON_SVG = mark_safe(
    '<svg xmlns="http://www.w3.org/2000/svg" width="11" height="11" '
    'viewBox="0 0 260 260" class="occasion-badge__icon">'
    '<g fill="currentColor">'
    '<path d="M136.73 242.05 c-13 -0.51 -25.19 -1.60 -45.96 -4.11 -16.22 '
    '-1.98 -26.81 -3.12 -35.93 -3.88 -6.07 -0.51 -20.08 -0.43 -24.50 0.13 '
    '-1.96 0.25 -3.78 0.53 -4.06 0.61 l-0.51 0.13 0.51 -0.51 c0.58 -0.58 '
    '2.64 -1.19 8 -2.36 8.84 -1.90 14.73 -2.39 26.46 -2.18 9.01 0.15 10.99 '
    '0.30 28.39 2.34 23 2.69 32.22 3.50 50.78 4.49 7.06 0.36 32.91 0.36 '
    '37.45 -0.03 12.77 -1.09 22.09 -2.44 29.99 -4.37 8.76 -2.11 13.71 -4.44 '
    '14.12 -6.65 0.18 -0.94 -0.43 -2.16 -1.32 -2.67 -1.35 -0.76 -0.63 -1.40 '
    '0.81 -0.69 1.60 0.81 2.74 2.26 2.74 3.43 0 2.16 -3.35 4.95 -8.68 7.26 '
    '-10.74 4.65 -27.60 7.87 -47.18 8.99 -3.86 0.20 -26.10 0.28 -31.10 0.08z '
    'M180.35 232.81 c-0.71 -0.25 -1.17 -0.99 -4.32 -6.96 -4.34 -8.18 -7.39 '
    '-14.37 -8.07 -16.45 -0.79 -2.39 -1.07 -5.54 -0.66 -7.67 0.28 -1.47 0.58 '
    '-2.18 2.77 -6.30 1.78 -3.30 1.57 -4.60 -1.96 -11.91 -2.51 -5.26 -5.84 '
    '-12.85 -7.74 -17.75 -1.02 -2.62 -1.68 -3.91 -2.21 -4.44 l-0.76 -0.74 '
    '-26.74 -0.08 -26.74 -0.05 -0.86 0.58 c-1.02 0.69 -1.42 1.45 -3.81 7.16 '
    '-2.01 4.77 -3.43 7.95 -6.68 14.65 -3.20 6.68 -3.55 7.72 -3.55 10.61 0 '
    '1.93 0.18 3.02 0.81 5.33 1.90 6.96 1.70 13.36 -0.56 18.74 -1.35 3.17 '
    '-4.09 7.06 -5.51 7.79 -0.61 0.33 -2.49 0.36 -12.97 0.23 -6.86 -0.10 '
    '-12.39 -0.28 -12.57 -0.41 -0.91 -0.74 -0.56 -7.64 0.69 -12.52 1.47 '
    '-5.84 3.94 -10.51 7.59 -14.40 2.54 -2.69 5.33 -4.62 9.09 -6.27 6.47 '
    '-2.87 6.83 -3.20 9.83 -9.12 2.87 -5.74 5.46 -11.30 7.13 -15.51 1.65 '
    '-4.14 1.80 -5.51 0.74 -6.35 -0.66 -0.51 -0.99 -0.53 -7.44 -0.53 -4.09 '
    '0 -7.13 -0.10 -7.74 -0.28 -2.06 -0.56 -3.12 -2.54 -2.36 -4.37 0.79 '
    '-1.83 0.66 -1.80 11.50 -1.96 11.15 -0.15 10.59 -0.03 11.83 -2.54 1.80 '
    '-3.73 7.95 -21.07 10.13 -28.67 1.57 -5.48 3.94 -15.03 4.16 -16.91 0.23 '
    '-1.68 -0.18 -2.84 -1.07 -3.20 -0.33 -0.13 -2.49 -0.23 -4.80 -0.23 '
    '-4.62 0 -5.51 -0.20 -6.40 -1.45 -1.17 -1.65 -0.81 -3.66 0.89 -4.80 0.76 '
    '-0.51 1.22 -0.56 6.73 -0.66 6.58 -0.13 7.19 -0.28 7.90 -1.78 1.73 '
    '-3.66 7.69 -40.09 7.87 -48.12 0.05 -1.60 -0.03 -1.90 -0.53 -2.41 -0.56 '
    '-0.56 -0.76 -0.58 -6.09 -0.71 -6.12 -0.15 -6.42 -0.23 -7.41 -1.85 '
    '-0.96 -1.55 -0.36 -3.63 1.29 -4.62 0.79 -0.46 1.45 -0.53 6.73 -0.63 '
    '6.50 -0.15 6.65 -0.18 7.19 -1.88 0.15 -0.43 0.51 -4.90 0.79 -9.93 0.28 '
    '-5.03 0.63 -9.70 0.76 -10.38 0.51 -2.46 1.57 -3.45 3.66 -3.45 1.40 0 '
    '2.51 0.96 2.92 2.46 0.28 0.99 0.66 5.81 1.29 16.55 0.30 5.05 0.53 5.87 '
    '1.70 6.32 0.41 0.15 2.92 0.30 5.92 0.36 4.42 0.08 5.33 0.15 6.04 0.53 '
    '2.23 1.22 2.46 4.52 0.38 5.92 -0.61 0.41 -1.40 0.51 -6.09 0.63 -5.89 '
    '0.15 -6.22 0.25 -6.50 1.70 -0.30 1.47 1.07 13.03 2.74 23.41 1.80 11.04 '
    '4.57 24.71 5.31 26.10 0.79 1.50 1.42 1.65 7.95 1.78 5.10 0.10 5.99 0.18 '
    '6.65 0.58 1.63 0.99 2.08 2.62 1.24 4.27 -0.96 1.88 -1.57 2.06 -7.01 '
    '2.06 l-4.67 0 -0.76 0.76 c-0.74 0.74 -0.76 0.86 -0.61 2.26 0.41 3.48 '
    '4.04 17.01 6.60 24.53 2.62 7.74 7.44 20.87 8.18 22.27 0.84 1.60 0.76 '
    '1.60 11.60 1.73 l9.88 0.13 0.86 0.94 c0.69 0.76 0.86 1.17 0.86 1.98 0 '
    '1.35 -0.56 2.41 -1.60 2.97 -0.71 0.41 -1.78 0.48 -8.46 0.58 -7.08 0.13 '
    '-7.72 0.15 -8.20 0.61 -1.09 0.99 -0.71 2.44 2.82 10.69 3.35 7.85 6.80 '
    '14.75 8.05 16.17 1.37 1.55 3 2.31 6.86 3.28 5.48 1.35 7.97 2.89 9.70 '
    '6.14 0.46 0.86 2.13 5.13 3.73 9.45 7.67 20.90 7.19 19.42 6.65 20.06 '
    '-0.48 0.58 -1.65 0.48 -2.08 -0.18 -0.43 -0.69 -4.60 -10.33 -7.57 -17.60 '
    '-1.14 -2.79 -2.31 -5.46 -2.59 -5.92 -0.63 -1.04 -2.06 -1.98 -3.28 -2.21 '
    '-1.19 -0.23 -3.15 0.69 -3.83 1.75 -1.07 1.70 -0.48 3.73 4.32 15.26 5.31 '
    '12.80 5.23 12.49 3.48 13.08 -1.88 0.61 -1.45 1.29 -7.74 -12.47 -2.36 '
    '-5.13 -4.57 -9.80 -4.93 -10.33 -0.96 -1.52 -2.06 -2.21 -3.61 -2.21 '
    '-1.02 0 -1.47 0.15 -2.21 0.71 -1.35 1.02 -1.80 2.01 -1.63 3.63 0.15 '
    '1.37 0.48 2.21 5.87 14.68 1.63 3.76 2.95 7.01 2.89 7.21 -0.10 0.51 '
    '-0.96 0.79 -1.65 0.53z"/>'
    '</g></svg>'
)


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin[Reservation]):
    list_display = (
        "name",
        "email",
        "display_date",
        "display_time",
        "guests",
        "table_number",
        "display_special_request",
        "status",
        "display_created_at",
    )
    list_editable = ("status", "table_number")
    list_filter = ("status", "table_number", "date")
    search_fields = ("name", "phone", "email", "special_request")
    readonly_fields = ("created_at", "updated_at")
    actions = (
        "confirm_reservations",
        "cancel_reservations",
        "complete_reservations",
    )

    fieldsets = (
        (_("Guest & Contacts"), {"fields": ("name", "phone", "email")}),
        (
            _("Visit Details"),
            {"fields": ("date", "time", "guests", "table_number")},
        ),
        (_("Status & Requests"), {"fields": ("status", "special_request")}),
        (
            _("System Info"),
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    @admin.display(ordering="date", description=_("Date"))
    def display_date(self, obj: Reservation) -> str:
        return obj.date.strftime("%d.%m.%Y")

    @admin.display(ordering="time", description=_("Time"))
    def display_time(self, obj: Reservation) -> str:
        return obj.time.strftime("%H:%M")

    @admin.display(ordering="created_at", description=_("Created"))
    def display_created_at(self, obj: Reservation) -> str:
        via = _("tel") if obj.source == Reservation.Source.MANAGER_PHONE else _("email")
        return f"{obj.created_at.strftime('%d.%m.%Y %H:%M')} ({via})"

    @admin.display(description=_("Request / Occasion"))
    def display_special_request(self, obj: Reservation) -> SafeString:
        if not obj.special_request or not obj.special_request.strip():
            return mark_safe('<span class="occasion-empty">—</span>')

        req = obj.special_request.strip()
        req_lower = req.lower()

        if any(w in req_lower for w in ["allerg", "алерг"]):
            variant = "allergy"
        elif any(w in req_lower for w in ["romantic", "романтич", "побачен", "love"]):
            variant = "romantic"
        elif any(w in req_lower for w in ["anniversary", "річниц", "заручин", "engagement"]):
            variant = "anniversary"
        elif any(w in req_lower for w in ["wedding", "весіл"]):
            variant = "wedding"
        elif any(w in req_lower for w in ["birthday", "народжен", "b-day"]):
            variant = "birthday"
        elif any(w in req_lower for w in ["business", "ділов", "переговор"]):
            variant = "business"
        elif any(w in req_lower for w in ["family", "родин", "сімейн"]):
            variant = "family"
        elif any(w in req_lower for w in ["new year", "новий рік", "celebrat", "урочист", "свят"]):
            variant = "celebration"
        else:
            variant = "default"

        short_text = req if len(req) <= 26 else f"{req[:23]}..."
        return format_html(
            '<span title="{}" class="occasion-badge occasion-badge--{}">{}{}</span>',
            req,
            variant,
            _EIFFEL_ICON_SVG,
            short_text,
        )

    def changelist_view(
        self,
        request: HttpRequest,
        extra_context: dict[str, object] | None = None,
    ) -> HttpResponse:
        expire_stale_reservations()
        return super().changelist_view(request, extra_context=extra_context)

    @admin.action(description=_("Confirm selected reservations"))
    def confirm_reservations(
        self,
        request: HttpRequest,
        queryset: QuerySet[Reservation],
    ) -> None:
        count = queryset.update(status=Reservation.Status.CONFIRMED)
        self.message_user(request, f"{_('Confirmed reservations:')} {count}")

    @admin.action(description=_("Cancel selected reservations"))
    def cancel_reservations(
        self,
        request: HttpRequest,
        queryset: QuerySet[Reservation],
    ) -> None:
        count = queryset.update(status=Reservation.Status.CANCELLED)
        self.message_user(request, f"{_('Cancelled reservations:')} {count}")

    @admin.action(description=_("Mark as completed (visit finished)"))
    def complete_reservations(
        self,
        request: HttpRequest,
        queryset: QuerySet[Reservation],
    ) -> None:
        count = queryset.update(status=Reservation.Status.COMPLETED)
        self.message_user(request, f"{_('Marked as completed:')} {count}")


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin[ContactMessage]):
    list_display = ("name", "email", "phone", "is_processed", "created_at")
    list_editable = ("is_processed",)
    list_filter = ("is_processed", "created_at")
    search_fields = ("name", "email", "message")
    readonly_fields = ("created_at",)


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin[NewsletterSubscriber]):
    list_display = (
        "display_email",
        "display_subscribed_at",
        "display_status",
    )
    search_fields = ("email",)
    readonly_fields = ("subscribed_at",)
    ordering = ("-subscribed_at",)
    date_hierarchy = "subscribed_at"
    list_per_page = 25

    @admin.display(description=_("Subscriber email"), ordering="email")
    def display_email(self, obj: NewsletterSubscriber) -> SafeString:
        return format_html(
            '<a href="mailto:{0}" style="font-weight:600;color:#f5d372;text-decoration:none;'
            'display:inline-flex;align-items:center;gap:6px;">'
            '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" '
            'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round">'
            '<rect width="20" height="16" x="2" y="4" rx="2"/>'
            '<path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>'
            '</svg>'
            '<span>{0}</span>'
            '</a>',
            obj.email,
        )

    @admin.display(description=_("Subscription date & time"), ordering="subscribed_at")
    def display_subscribed_at(self, obj: NewsletterSubscriber) -> str:
        return f"{obj.subscribed_at.strftime('%d.%m.%Y')}, {obj.subscribed_at.strftime('%H:%M')}"

    @admin.display(description=_("Status"))
    def display_status(self, obj: NewsletterSubscriber) -> SafeString:
        return format_html(
            '<span style="display:inline-flex;align-items:center;gap:5px;padding:3px 10px;'
            'border-radius:10px;background:rgba(91,208,102,0.14);color:#86efac;'
            'font-size:12px;font-weight:600;border:1px solid rgba(91,208,102,0.35);">'
            '{0} {1}'
            '</span>',
            _EIFFEL_ICON_SVG,
            _("Active"),
        )


@admin.register(EmailOutbox)
class EmailOutboxAdmin(admin.ModelAdmin[EmailOutbox]):
    list_display = (
        "created_at",
        "status",
        "recipient_email",
        "subject",
        "attempts",
        "sent_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("recipient_email", "subject", "last_error")
    readonly_fields = (
        "recipient_email",
        "subject",
        "body_text",
        "body_html",
        "status",
        "attempts",
        "last_error",
        "created_at",
        "sent_at",
    )
    ordering = ("-created_at",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: EmailOutbox | None = None,
    ) -> bool:
        return False

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: EmailOutbox | None = None,
    ) -> bool:
        return False
