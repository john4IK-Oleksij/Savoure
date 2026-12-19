import logging
import random
import uuid
from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.urls import reverse

from config.emails import send_email_with_status
from reservations.models import EmailOutbox, Reservation

logger = logging.getLogger("savoure.security")
error_logger = logging.getLogger("savoure.errors")

HOLD_DURATION = timedelta(minutes=5)
CONFIRMATION_DURATION = timedelta(hours=12)
CONFIRMATION_MAX_AGE_SECONDS = int(CONFIRMATION_DURATION.total_seconds())
MANAGEMENT_MAX_AGE_SECONDS = int(timedelta(days=30).total_seconds())
MAX_EMAIL_ATTEMPTS = 3


def clean_email_subject(subject: str) -> str:
    """Prevent Email Header Injection by stripping CR/LF characters."""
    return " ".join(subject.replace("\r", " ").replace("\n", " ").split())[:255]


def generate_confirmation_token(public_id: uuid.UUID) -> str:
    signer = TimestampSigner(salt="savoure-reservation-confirm")
    return signer.sign(str(public_id))


def generate_management_token(public_id: uuid.UUID) -> str:
    signer = TimestampSigner(salt="savoure-reservation-manage")
    return signer.sign(str(public_id))


def verify_management_token(public_id: uuid.UUID, token: str) -> bool:
    signer = TimestampSigner(salt="savoure-reservation-manage")
    try:
        unsigned_value = signer.unsign(token, max_age=MANAGEMENT_MAX_AGE_SECONDS)
    except (SignatureExpired, BadSignature):
        return False
    return unsigned_value == str(public_id)


def pick_random_free_table(visit_date: date, visit_time: time) -> int | None:
    """Return a random free table number (1..12) for the given date & time, or None if full."""
    taken = set(
        Reservation.objects.filter(
            date=visit_date,
            time=visit_time,
            table_number__isnull=False,
            status__in=Reservation.ACTIVE_STATUSES,
        ).values_list("table_number", flat=True)
    )
    free_tables = [n for n in range(1, 13) if n not in taken]
    return random.choice(free_tables) if free_tables else None


def expire_stale_reservations() -> int:
    """
    Atomically expire stale 5-min holds and 12-hour unconfirmed email bookings
    so tables are never permanently exhausted.
    """
    now = datetime.now(dt_timezone.utc)
    fallback_cutoff = now - timedelta(hours=12)
    updated = Reservation.objects.filter(
        Q(
            status__in=(Reservation.Status.HOLD, Reservation.Status.AWAITING_CONFIRMATION),
            expires_at__isnull=False,
            expires_at__lte=now,
        )
        | Q(
            status=Reservation.Status.AWAITING_CONFIRMATION,
            expires_at__isnull=True,
            created_at__lte=fallback_cutoff,
        )
    ).update(status=Reservation.Status.EXPIRED, updated_at=now)
    if updated:
        logger.info("Expired %s stale reservations.", updated)
    return updated


def create_guest_reservation(
    *,
    name: str,
    email: str,
    phone: str,
    visit_date: date,
    visit_time: time,
    guests: int,
    table_number: int | None,
    occasion: str = Reservation.Occasion.NONE,
    special_request: str = "",
    idempotency_key: str | None = None,
    user: Any | None = None,
    base_url: str = "",
) -> Reservation:
    """
    Atomically reserve a table for a website guest and enqueue a confirmation email
    in EmailOutbox within the same DB transaction.
    """
    cleaned_email = email.strip()
    validate_email(cleaned_email)

    now = datetime.now(dt_timezone.utc)
    expires_at = now + CONFIRMATION_DURATION

    with transaction.atomic():
        if idempotency_key:
            existing = Reservation.objects.filter(idempotency_key=idempotency_key).first()
            if existing is not None:
                return existing

        # Release any stale holds/unconfirmed bookings before checking slot availability
        expire_stale_reservations()

        if table_number is None:
            table_number = pick_random_free_table(visit_date, visit_time)
            if table_number is None:
                raise ValidationError("На жаль, на обраний час усі 12 столиків уже зайняті.")

        if table_number is not None:
            conflict = (
                Reservation.objects.select_for_update()
                .filter(
                    date=visit_date,
                    time=visit_time,
                    table_number=table_number,
                    status__in=Reservation.ACTIVE_STATUSES,
                )
                .exists()
            )
            if conflict:
                raise ValidationError(
                    "Обраний столик на цей час уже зайнятий. Будь ласка, оберіть інший."
                )

        try:
            with transaction.atomic():
                reservation = Reservation.objects.create(
                    idempotency_key=idempotency_key or None,
                    user=user if (user and getattr(user, "is_authenticated", False)) else None,
                    source=Reservation.Source.WEBSITE_GUEST,
                    name=name.strip(),
                    email=cleaned_email,
                    phone=phone.strip(),
                    date=visit_date,
                    time=visit_time,
                    guests=guests,
                    table_number=table_number,
                    occasion=occasion,
                    special_request=special_request.strip(),
                    status=Reservation.Status.AWAITING_CONFIRMATION,
                    expires_at=expires_at,
                )
        except IntegrityError as exc:
            if idempotency_key:
                existing = Reservation.objects.filter(
                    idempotency_key=idempotency_key
                ).first()
                if existing is not None:
                    return existing
            raise ValidationError(
                "Столик щойно забронювали. Будь ласка, оберіть інший столик або час."
            ) from exc

        token = generate_confirmation_token(reservation.public_id)
        confirm_path = reverse(
            "reservations:confirm_reservation",
            kwargs={"public_id": reservation.public_id, "token": token},
        )
        confirm_url = f"{base_url.rstrip('/')}{confirm_path}" if base_url else confirm_path

        manage_token = generate_management_token(reservation.public_id)
        manage_path = reverse(
            "reservations:manage_reservation",
            kwargs={"public_id": reservation.public_id, "token": manage_token},
        )
        manage_url = f"{base_url.rstrip('/')}{manage_path}" if base_url else manage_path

        subject = clean_email_subject(
            f"Savoure — Confirm your table reservation ({visit_date:%d.%m.%Y} {visit_time:%H:%M})"
        )
        body_text = (
            f"Hello {reservation.name},\n\n"
            f"Please confirm your Savoure table reservation within 12 hours:\n"
            f"Date: {visit_date:%d.%m.%Y} at {visit_time:%H:%M}\n"
            f"Table: №{reservation.table_number}\n"
            f"Guests: {guests}\n"
            f"Confirmation link: {confirm_url}\n"
            f"Manage or cancel reservation: {manage_url}\n\n"
            f"If not confirmed within 12 hours, the reservation will be automatically cancelled."
        )

        # Queue email in EmailOutbox (atomic with reservation)
        outbox = EmailOutbox.objects.create(
            recipient_email=cleaned_email,
            subject=subject,
            body_text=body_text,
            status=EmailOutbox.Status.PENDING,
        )

    # Send email SYNCHRONOUSLY via Brevo API (non-blocking per request)
    # Each concurrent user request → separate email send, no waiting for each other
    contact_url = f"{base_url.rstrip('/')}/contact/" if base_url else "/contact/"
    reservation_number = str(reservation.public_id)[:8].upper()
    sent, last_error = send_email_with_status(
        subject=outbox.subject,
        recipient_list=[outbox.recipient_email],
        template_name="emails/reservation_confirmation.html",
        context={
            "name": reservation.name,
            "visit_date": visit_date,
            "visit_time": visit_time,
            "table_number": reservation.table_number,
            "guests": guests,
            "confirm_url": confirm_url,
            "manage_url": manage_url,
            "reservation_number": reservation_number,
            "contact_url": contact_url,
        },
    )

    # Persist real delivery status and error details in EmailOutbox
    outbox.attempts += 1
    if sent:
        outbox.status = EmailOutbox.Status.ACCEPTED
        outbox.sent_at = datetime.now(dt_timezone.utc)
        outbox.last_error = ""
    else:
        outbox.status = (
            EmailOutbox.Status.FAILED
            if outbox.attempts >= MAX_EMAIL_ATTEMPTS
            else EmailOutbox.Status.PENDING
        )
        outbox.last_error = last_error[:1000]
        error_logger.error("Reservation #%s email failed: %s", reservation.pk, last_error)
    outbox.save(update_fields=["status", "attempts", "sent_at", "last_error"])

    return reservation


def confirm_reservation_by_token(public_id: uuid.UUID, token: str) -> tuple[bool, str]:
    """
    Verify signed confirmation token (valid 12h) and confirm reservation atomically.
    """
    signer = TimestampSigner(salt="savoure-reservation-confirm")
    try:
        unsigned_value = signer.unsign(token, max_age=CONFIRMATION_MAX_AGE_SECONDS)
    except SignatureExpired:
        expire_stale_reservations()
        return False, "Термін дії посилання підтвердження (12 годин) минув. Бронювання скасовано."
    except BadSignature:
        return False, "Недійсне посилання підтвердження бронювання."

    if unsigned_value != str(public_id):
        return False, "Посилання не відповідає цьому бронюванню."

    now = datetime.now(dt_timezone.utc)
    with transaction.atomic():
        reservation = Reservation.objects.select_for_update().filter(public_id=public_id).first()
        if reservation is None:
            return False, "Бронювання не знайдено."

        if reservation.status == Reservation.Status.CONFIRMED:
            return True, "Ваше бронювання вже підтверджено. Чекаємо на вас у Savoure!"

        if reservation.status not in (
            Reservation.Status.AWAITING_CONFIRMATION,
            Reservation.Status.PENDING,
        ):
            return False, "Це бронювання вже скасоване або прострочене."

        if reservation.expires_at and reservation.expires_at <= now:
            reservation.status = Reservation.Status.EXPIRED
            reservation.save(update_fields=["status", "updated_at"])
            return False, "Час підтвердження (12 годин) вичерпано. Бронювання анульовано."

        reservation.status = Reservation.Status.CONFIRMED
        reservation.confirmed_at = now
        reservation.email_verified_at = now
        reservation.expires_at = None
        reservation.save(
            update_fields=[
                "status",
                "confirmed_at",
                "email_verified_at",
                "expires_at",
                "updated_at",
            ]
        )
        return True, "Дякуємо! Ваше бронювання столика у Savoure успішно підтверджено."


def cancel_reservation_by_management_token(
    public_id: uuid.UUID,
    token: str,
) -> tuple[bool, str]:
    """
    Verify signed management token and cancel an eligible reservation atomically.
    Idempotent on already-cancelled reservations; enqueues cancellation notice email.
    """
    if not verify_management_token(public_id, token):
        return False, "Недійсне або прострочене посилання керування бронюванням."

    with transaction.atomic():
        reservation = Reservation.objects.select_for_update().filter(public_id=public_id).first()
        if reservation is None:
            return False, "Бронювання не знайдено."

        if reservation.status == Reservation.Status.CANCELLED:
            return True, "Це бронювання вже скасовано."

        if reservation.status in (
            Reservation.Status.EXPIRED,
            Reservation.Status.COMPLETED,
        ):
            return False, "Це бронювання вже не можна скасувати онлайн."

        reservation.status = Reservation.Status.CANCELLED
        reservation.expires_at = None
        reservation.save(update_fields=["status", "expires_at", "updated_at"])

        if reservation.email:
            EmailOutbox.objects.create(
                recipient_email=reservation.email,
                subject=clean_email_subject(
                    f"Savoure — Reservation cancelled "
                    f"({reservation.date:%d.%m.%Y} {reservation.time:%H:%M})"
                ),
                body_text=(
                    f"Hello {reservation.name},\n\n"
                    f"Your reservation for {reservation.date:%d.%m.%Y} at "
                    f"{reservation.time:%H:%M} ({reservation.guests} guests) has been cancelled "
                    f"and your table has been released.\n\n"
                    f"We hope to welcome you another time at Savoure."
                ),
                status=EmailOutbox.Status.PENDING,
            )

    return True, "Ваше бронювання успішно скасовано. Столик звільнено."


def process_email_outbox(batch_size: int = 20) -> dict[str, int]:
    """
    Send pending EmailOutbox messages outside DB transactions (Brevo SMTP or configured backend).
    """
    stats = {"accepted": 0, "failed": 0}
    pending_ids = list(
        EmailOutbox.objects.filter(
            status=EmailOutbox.Status.PENDING,
            attempts__lt=MAX_EMAIL_ATTEMPTS,
        )
        .order_by("created_at")
        .values_list("pk", flat=True)[:batch_size]
    )

    for outbox_id in pending_ids:
        with transaction.atomic():
            item = (
                EmailOutbox.objects.select_for_update()
                .filter(pk=outbox_id, status=EmailOutbox.Status.PENDING)
                .first()
            )
            if item is None:
                continue
            item.status = EmailOutbox.Status.SENDING
            item.attempts += 1
            item.save(update_fields=["status", "attempts"])

        try:
            validate_email(item.recipient_email)
            msg = EmailMultiAlternatives(
                subject=clean_email_subject(item.subject),
                body=item.body_text,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[item.recipient_email],
            )
            if item.body_html:
                msg.attach_alternative(item.body_html, "text/html")
            msg.send(fail_silently=False)

            item.status = EmailOutbox.Status.ACCEPTED
            item.sent_at = datetime.now(dt_timezone.utc)
            item.last_error = ""
            item.save(update_fields=["status", "sent_at", "last_error"])
            stats["accepted"] += 1
        except Exception as exc:
            error_logger.error("EmailOutbox #%s failed: %s", item.pk, exc)
            item.last_error = str(exc)[:1000]
            item.status = (
                EmailOutbox.Status.FAILED
                if item.attempts >= MAX_EMAIL_ATTEMPTS
                else EmailOutbox.Status.PENDING
            )
            item.save(update_fields=["status", "last_error"])
            stats["failed"] += 1

    return stats
