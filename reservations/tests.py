from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from reservations.models import EmailOutbox, Reservation
from reservations.services import (
    clean_email_subject,
    confirm_reservation_by_token,
    create_guest_reservation,
    expire_stale_reservations,
    generate_confirmation_token,
    process_email_outbox,
)


class ReservationServicesTests(TestCase):
    def test_clean_email_subject_strips_crlf(self) -> None:
        cleaned = clean_email_subject("Hello\r\nBcc: attacker@evil.example\nTest")
        self.assertNotIn("\r", cleaned)
        self.assertNotIn("\n", cleaned)
        self.assertEqual(cleaned, "Hello Bcc: attacker@evil.example Test")

    def test_create_guest_reservation_enqueues_email_and_prevents_double_booking(self) -> None:
        visit_date = date(2026, 12, 20)
        visit_time = time(19, 0)

        res = create_guest_reservation(
            name="Alice",
            email="alice@example.com",
            phone="+380991112233",
            visit_date=visit_date,
            visit_time=visit_time,
            guests=2,
            table_number=1,
            idempotency_key="idem-key-1",
        )
        self.assertEqual(res.status, Reservation.Status.AWAITING_CONFIRMATION)
        self.assertEqual(EmailOutbox.objects.count(), 1)

        # Idempotent retry returns the same reservation without duplicating email
        same_res = create_guest_reservation(
            name="Alice",
            email="alice@example.com",
            phone="+380991112233",
            visit_date=visit_date,
            visit_time=visit_time,
            guests=2,
            table_number=1,
            idempotency_key="idem-key-1",
        )
        self.assertEqual(res.pk, same_res.pk)
        self.assertEqual(EmailOutbox.objects.count(), 1)

        # Second guest trying the same table & slot is rejected
        with self.assertRaises(ValidationError):
            create_guest_reservation(
                name="Bob",
                email="bob@example.com",
                phone="",
                visit_date=visit_date,
                visit_time=visit_time,
                guests=2,
                table_number=1,
            )

    def test_confirm_reservation_by_token_and_expiration(self) -> None:
        res = create_guest_reservation(
            name="Clara",
            email="clara@example.com",
            phone="",
            visit_date=date(2026, 12, 21),
            visit_time=time(20, 0),
            guests=4,
            table_number=2,
        )
        token = generate_confirmation_token(res.public_id)
        ok, _ = confirm_reservation_by_token(res.public_id, token)
        self.assertTrue(ok)
        res.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.CONFIRMED)
        self.assertIsNotNone(res.confirmed_at)

    def test_expire_stale_reservations_releases_slot(self) -> None:
        past = datetime.now(dt_timezone.utc) - timedelta(minutes=10)
        res = Reservation.objects.create(
            name="Expired Guest",
            email="expired@example.com",
            date=date(2026, 12, 22),
            time=time(18, 0),
            guests=2,
            table_number=3,
            status=Reservation.Status.HOLD,
            expires_at=past,
        )
        expired_count = expire_stale_reservations()
        self.assertEqual(expired_count, 1)
        res.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.EXPIRED)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_process_email_outbox_sends_and_marks_accepted(self) -> None:
        create_guest_reservation(
            name="Diana",
            email="diana@example.com",
            phone="",
            visit_date=date(2026, 12, 23),
            visit_time=time(19, 30),
            guests=2,
            table_number=4,
        )
        stats = process_email_outbox()
        self.assertEqual(stats["accepted"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(EmailOutbox.objects.first().status, EmailOutbox.Status.ACCEPTED)
