from django.db import models
from django.db.models import Q


class Visitor(models.Model):
    reference = models.CharField(max_length=24, primary_key=True)
    features = models.JSONField()
    model_version = models.CharField(max_length=60)
    score = models.FloatField()
    tier = models.CharField(
        max_length=10, choices=[("high", "High"), ("medium", "Medium"), ("low", "Low")]
    )

    class Meta:
        ordering = ["-score", "reference"]
        indexes = [models.Index(fields=["tier", "-score", "reference"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(score__gte=0, score__lte=1), name="probability_range"
            ),
        ]

    def __str__(self):
        return self.reference

    @property
    def percent(self):
        return round(100 * self.score, 1)


class Decision(models.Model):
    """An append-only review history scoped to an analyst or an opaque demo session."""

    class State(models.TextChoices):
        OPEN = "open", "Open"
        WATCH = "watch", "Watch"
        PRIORITY = "priority", "Prioritize"
        DONE = "done", "Reviewed"

    class Reason(models.TextChoices):
        RETURNED = "return", "Recent activity"
        ABSENCE = "absence", "Long absence"
        CART = "cart", "Cart activity"
        LOYALTY = "loyalty", "Purchase history"
        OTHER = "manual", "Manual check"

    visitor = models.ForeignKey(Visitor, on_delete=models.PROTECT, related_name="decisions")
    reviewer = models.CharField(max_length=72, db_index=True)
    revision = models.PositiveIntegerField()
    state = models.CharField(max_length=12, choices=State)
    reason = models.CharField(max_length=12, choices=Reason)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-revision"]
        constraints = [
            models.UniqueConstraint(
                fields=["reviewer", "visitor", "revision"], name="one_review_per_revision"
            )
        ]

    def __str__(self):
        return f"{self.visitor_id} revision {self.revision}"
