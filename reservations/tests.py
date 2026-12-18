from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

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
        EmailOutbox.objects.create(
            recipient_email="diana@example.com",
            subject="Test Outbox",
            body_text="Hello Diana",
            status=EmailOutbox.Status.PENDING,
        )
        stats = process_email_outbox()
        self.assertEqual(stats["accepted"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(EmailOutbox.objects.first().status, EmailOutbox.Status.ACCEPTED)


class ReservationViewTests(TestCase):
    def setUp(self) -> None:
        from django.core.cache import cache

        cache.clear()
        self.visit_date = date.today() + timedelta(days=30)
        self.data = {
            "name": "Guest",
            "email": "guest@example.com",
            "phone": "+380991112233",
            "date": self.visit_date.isoformat(),
            "time": "19:00",
            "guests": "2",
            "table_number": "1",
            "special_request": "Window",
        }

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_form_creates_email_and_confirmation_link_works(self) -> None:
        user = get_user_model().objects.create_user(username="guest")
        self.client.force_login(user)

        response = self.client.post(reverse("reservations:reserve"), self.data)

        self.assertRedirects(response, reverse("reservations:reserve"))
        reservation = Reservation.objects.get()
        self.assertEqual(reservation.status, Reservation.Status.AWAITING_CONFIRMATION)
        self.assertEqual(reservation.user, user)
        self.assertIsNotNone(reservation.expires_at)
        email = EmailOutbox.objects.get()
        self.assertEqual(email.recipient_email, self.data["email"])
        self.assertEqual(email.status, EmailOutbox.Status.ACCEPTED)
        self.assertEqual(len(mail.outbox), 1)
        confirmation_url = next(
            line.removeprefix("Confirmation link: ")
            for line in email.body_text.splitlines()
            if line.startswith("Confirmation link: ")
        )
        self.assertTrue(confirmation_url.startswith("http://testserver/"))
        self.client.get(confirmation_url)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CONFIRMED)

    def test_occupied_table_is_rejected_without_new_email(self) -> None:
        self.client.post(reverse("reservations:reserve"), self.data)
        response = self.client.post(reverse("reservations:reserve"), self.data)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Reservation.objects.count(), 1)
        self.assertEqual(EmailOutbox.objects.count(), 1)
        self.assertContains(response, "зайнятий")
        self.assertContains(response, 'name="name" value="Guest"')
        self.assertContains(response, '<option value="1" selected>')
        self.assertContains(response, ">Window</textarea>")

    def test_no_free_table_reports_error(self) -> None:
        for number in range(1, 13):
            Reservation.objects.create(
                name="Previous Guest",
                date=self.visit_date,
                time=time(19, 0),
                guests=2,
                table_number=number,
                status=Reservation.Status.CONFIRMED,
            )
        self.data["table_number"] = ""

        response = self.client.post(reverse("reservations:reserve"), self.data)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "усі 12 столиків уже зайняті")
        self.assertEqual(Reservation.objects.count(), 12)
        self.assertFalse(EmailOutbox.objects.exists())

    def test_expired_table_can_be_reserved_again(self) -> None:
        expired = Reservation.objects.create(
            name="Previous Guest",
            date=self.visit_date,
            time=time(19, 0),
            guests=2,
            table_number=1,
            status=Reservation.Status.AWAITING_CONFIRMATION,
            expires_at=timezone.now() - timedelta(minutes=1),
        )

        response = self.client.post(reverse("reservations:reserve"), self.data)

        self.assertRedirects(response, reverse("reservations:reserve"))
        expired.refresh_from_db()
        self.assertEqual(expired.status, Reservation.Status.EXPIRED)
        self.assertEqual(EmailOutbox.objects.count(), 1)

    def test_email_is_required_on_server(self) -> None:
        self.data["email"] = ""
        response = self.client.post(reverse("reservations:reserve"), self.data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Reservation.objects.exists())
        self.assertFalse(EmailOutbox.objects.exists())


class Iteration5ReservationOutboxTests(TestCase):
    def test_confirm_by_token_sets_email_verified_at_and_rejects_hold(self) -> None:
        from datetime import date, time, timedelta
        from datetime import timezone as dt_timezone

        from reservations.services import (
            confirm_reservation_by_token,
            generate_confirmation_token,
        )

        # 1. HOLD reservation cannot be confirmed by token
        hold_res = Reservation.objects.create(
            name="Hold Guest",
            email="hold@example.com",
            date=date(2026, 12, 28),
            time=time(19, 0),
            guests=2,
            table_number=4,
            status=Reservation.Status.HOLD,
            expires_at=datetime.now(dt_timezone.utc) + timedelta(minutes=5),
        )
        ok_hold, _ = confirm_reservation_by_token(
            hold_res.public_id,
            generate_confirmation_token(hold_res.public_id),
        )
        self.assertFalse(ok_hold)
        hold_res.refresh_from_db()
        self.assertEqual(hold_res.status, Reservation.Status.HOLD)

        # 2. AWAITING_CONFIRMATION sets both confirmed_at and email_verified_at
        awaiting = Reservation.objects.create(
            name="Verify Guest",
            email="verify@example.com",
            date=date(2026, 12, 28),
            time=time(20, 0),
            guests=2,
            table_number=5,
            status=Reservation.Status.AWAITING_CONFIRMATION,
            expires_at=datetime.now(dt_timezone.utc) + timedelta(hours=12),
        )
        ok, _ = confirm_reservation_by_token(
            awaiting.public_id,
            generate_confirmation_token(awaiting.public_id),
        )
        self.assertTrue(ok)
        awaiting.refresh_from_db()
        self.assertEqual(awaiting.status, Reservation.Status.CONFIRMED)
        self.assertIsNotNone(awaiting.confirmed_at)
        self.assertIsNotNone(awaiting.email_verified_at)

    def test_transient_initial_email_failure_stays_pending_for_outbox_retry(self) -> None:
        from datetime import date, time
        from unittest.mock import patch

        from reservations.services import create_guest_reservation, process_email_outbox

        with patch(
            "reservations.services.send_email_with_status",
            return_value=(False, "Temporary SMTP timeout"),
        ):
            res = create_guest_reservation(
                name="Retry Guest",
                email="retry@example.com",
                phone="",
                visit_date=date(2026, 12, 29),
                visit_time=time(19, 0),
                guests=2,
                table_number=6,
                idempotency_key="iter5-retry-key-1",
            )

        self.assertEqual(res.status, Reservation.Status.AWAITING_CONFIRMATION)
        outbox = EmailOutbox.objects.get(recipient_email="retry@example.com")
        self.assertEqual(outbox.status, EmailOutbox.Status.PENDING)
        self.assertEqual(outbox.attempts, 1)

        # Retrying via process_email_outbox succeeds (using Django test locmem backend)
        stats = process_email_outbox()
        self.assertEqual(stats["accepted"], 1)
        outbox.refresh_from_db()
        self.assertEqual(outbox.status, EmailOutbox.Status.ACCEPTED)
        self.assertEqual(outbox.attempts, 2)


class AnonymousReservationManagementTests(TestCase):
    def test_valid_signed_link_views_and_cancels_idempotently(self) -> None:
        from datetime import date, time

        from reservations.services import generate_management_token

        res = Reservation.objects.create(
            name="Anon Guest",
            email="anon@example.com",
            date=date(2026, 12, 30),
            time=time(19, 0),
            guests=2,
            table_number=9,
            status=Reservation.Status.CONFIRMED,
        )
        token = generate_management_token(res.public_id)
        manage_url = reverse(
            "reservations:manage_reservation",
            kwargs={"public_id": res.public_id, "token": token},
        )
        cancel_url = reverse(
            "reservations:cancel_reservation",
            kwargs={"public_id": res.public_id, "token": token},
        )

        # GET manage page succeeds
        resp = self.client.get(manage_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Anon Guest")
        self.assertContains(resp, "cancel-confirm-modal")

        # POST cancel atomically cancels and enqueues cancellation email
        cancel_resp = self.client.post(cancel_url)
        self.assertEqual(cancel_resp.status_code, 302)
        res.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.CANCELLED)
        self.assertEqual(
            EmailOutbox.objects.filter(
                recipient_email="anon@example.com",
                subject__icontains="cancelled",
            ).count(),
            1,
        )

        # Repeated POST is idempotent (no duplicate cancellation email)
        repeat_resp = self.client.post(cancel_url)
        self.assertEqual(repeat_resp.status_code, 302)
        self.assertEqual(
            EmailOutbox.objects.filter(
                recipient_email="anon@example.com",
                subject__icontains="cancelled",
            ).count(),
            1,
        )

    def test_tampered_or_mismatched_token_denied_with_403(self) -> None:
        from datetime import date, time

        from reservations.services import generate_management_token

        res1 = Reservation.objects.create(
            name="Guest One",
            email="one@example.com",
            date=date(2026, 12, 30),
            time=time(19, 0),
            guests=2,
            table_number=10,
            status=Reservation.Status.CONFIRMED,
        )
        res2 = Reservation.objects.create(
            name="Guest Two",
            email="two@example.com",
            date=date(2026, 12, 30),
            time=time(20, 0),
            guests=2,
            table_number=11,
            status=Reservation.Status.CONFIRMED,
        )
        token_for_res1 = generate_management_token(res1.public_id)

        # Using res1's token on res2's public_id -> 403
        bad_manage = reverse(
            "reservations:manage_reservation",
            kwargs={"public_id": res2.public_id, "token": token_for_res1},
        )
        bad_cancel = reverse(
            "reservations:cancel_reservation",
            kwargs={"public_id": res2.public_id, "token": token_for_res1},
        )
        self.assertEqual(self.client.get(bad_manage).status_code, 403)
        self.assertEqual(self.client.post(bad_cancel).status_code, 403)
        res2.refresh_from_db()
        self.assertEqual(res2.status, Reservation.Status.CONFIRMED)

    def test_confirmation_email_includes_signed_management_link(self) -> None:
        from datetime import date, time

        from reservations.services import create_guest_reservation

        res = create_guest_reservation(
            name="Link Guest",
            email="link@example.com",
            phone="",
            visit_date=date(2026, 12, 31),
            visit_time=time(19, 0),
            guests=2,
            table_number=12,
        )
        outbox = EmailOutbox.objects.get(recipient_email="link@example.com")
        self.assertIn(f"/reservations/manage/{res.public_id}/", outbox.body_text)
