from typing import Any

from django.core.management.base import BaseCommand

from reservations.services import process_email_outbox


class Command(BaseCommand):
    help = "Processes pending emails in EmailOutbox (Brevo SMTP / configured backend)."

    def handle(self, *args: Any, **options: Any) -> None:
        stats = process_email_outbox()
        self.stdout.write(
            self.style.SUCCESS(
                f"Processed EmailOutbox: accepted={stats['accepted']}, failed={stats['failed']}."
            )
        )
