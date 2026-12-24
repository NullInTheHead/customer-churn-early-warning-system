from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from cases.models import Decision


class Command(BaseCommand):
    help = "Remove expired sessions and guest reviews older than 24 hours."

    def handle(self, *args, **options):
        call_command("clearsessions")
        count, _ = Decision.objects.filter(
            reviewer__startswith="demo:", created_at__lt=timezone.now() - timedelta(days=1)
        ).delete()
        self.stdout.write(f"Removed {count} old sample reviews")
