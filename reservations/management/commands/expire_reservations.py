from typing import Any

from django.core.management.base import BaseCommand

from reservations.services import expire_stale_reservations


class Command(BaseCommand):
    help = "Expires stale 5-min holds and 12-hour unconfirmed email reservations."

    def handle(self, *args: Any, **options: Any) -> None:
        count = expire_stale_reservations()
        self.stdout.write(self.style.SUCCESS(f"Expired {count} stale reservation(s)."))
