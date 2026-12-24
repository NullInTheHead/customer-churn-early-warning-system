import csv
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from cases.models import Visitor
from cases.scoring import current_model, validate


def samples():
    """Simulate events with correlated days, purchase history and frequency. No real IDs."""
    rng = random.Random(20261224)
    for index in range(1, 241):
        last = rng.choice([0, 0, 1, 2, 3, 5, 8, 12, 17, 24, 36, 45, 50])
        active = rng.randint(1, min(16, 60 - last))
        days = sorted([last, *rng.sample(range(last + 1, 60), active - 1)])
        events = [last] * rng.randint(5, 11)
        for day in days[1:]:
            events.extend([day] * rng.randint(1, 8))
        orders = [day for day in events if rng.random() < 0.025]
        yield {
            "reference": f"RR-{index + 1000}",
            "days_since_visit": last,
            "events": len(events),
            "active_days": active,
            "recent_events": sum(day < 7 for day in events),
            "cart_adds": rng.randint(0, (len(events) - len(orders)) // 4),
            "orders": len(orders),
            "days_since_order": min(orders, default=60),
            "span_days": days[-1] - last,
        }


class Command(BaseCommand):
    help = "Score a validated snapshot into an empty database. Existing reviews are never reassigned."

    def add_arguments(self, parser):
        choice = parser.add_mutually_exclusive_group(required=True)
        choice.add_argument("--sample", action="store_true")
        choice.add_argument("--csv")

    def handle(self, *args, **options):
        if options["csv"] and settings.DEMO:
            raise CommandError("Custom data is disabled in demo mode")
        if options["sample"]:
            self.install(samples(), sample=True)
        else:
            with open(options["csv"], encoding="utf-8-sig", newline="") as src:
                rows = csv.DictReader(src)
                if not rows.fieldnames or len(rows.fieldnames) != len(set(rows.fieldnames)):
                    raise CommandError("Missing or duplicate column names")
                self.install(rows, sample=False)

    def install(self, rows, *, sample):
        model = current_model()
        records = {}
        for i, row in enumerate(rows, start=2):
            if i > 50001:
                raise CommandError("Limit is 50,000 records per workspace")
            try:
                features = validate(row)
            except (ValueError, TypeError) as exc:
                raise CommandError(f"Row {i}: {exc}") from exc
            ref = row["reference"]
            if ref in records:
                raise CommandError(f"Duplicate reference at row {i}")
            pred = model.predict(features)
            records[ref] = Visitor(
                reference=ref,
                features=features,
                model_version=model.version,
                score=pred.score,
                tier=pred.tier,
            )
        if not records:
            raise CommandError("Snapshot is empty")
        with transaction.atomic():
            if Visitor.objects.exists():
                if (
                    sample
                    and len(records) == Visitor.objects.count()
                    and all(
                        (
                            v.reference in records
                            and v.features == records[v.reference].features
                            and v.model_version == model.version
                            and v.score == records[v.reference].score
                        )
                        for v in Visitor.objects.all()
                    )
                ):
                    self.stdout.write("Sample already loaded")
                    return
                raise CommandError("Use a fresh database for a new snapshot")
            Visitor.objects.bulk_create(records.values(), batch_size=250)
        self.stdout.write(f"Scored {len(records)} visitors")
