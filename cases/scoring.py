import re
from functools import lru_cache

from scoring.model import FEATURES, LOOKBACK, MIN_EVENTS, Model

LABELS = {
    "days_since_visit": "Days since last activity",
    "events": "Total events",
    "active_days": "Days active",
    "recent_events": "Events in the last 7 days",
    "cart_adds": "Cart additions",
    "orders": "Distinct orders",
    "days_since_order": "Days since last order",
    "span_days": "Days between first and last activity",
}


@lru_cache(maxsize=1)
def current_model():
    return Model.load()


def validate(row):
    if set(row) != {"reference", *FEATURES}:
        raise ValueError("Unexpected input columns")
    if not re.fullmatch(r"[A-Z][A-Z0-9-]{2,23}", row["reference"] or ""):
        raise ValueError("Use an opaque uppercase visitor reference")
    values = {}
    for field in FEATURES:
        raw = str(row[field])
        if not re.fullmatch(r"[0-9]{1,5}", raw):
            raise ValueError(f"{field} must be a whole count")
        values[field] = int(raw)
    n = values["events"]
    active = values["active_days"]
    since = values["days_since_visit"]
    span = values["span_days"]
    recent = values["recent_events"]
    orders = values["orders"]
    elapsed = values["days_since_order"]
    if not MIN_EVENTS <= n <= 200 * active or not 1 <= active <= min(n, LOOKBACK):
        raise ValueError("Invalid event or active day count")
    if span + since >= LOOKBACK or span < active - 1 or (active == 1) != (span == 0):
        raise ValueError("Activity span is inconsistent")
    if recent > n or (since < 7) != bool(recent) or (span + since < 7) != (recent == n):
        raise ValueError("Recent activity is inconsistent")
    if orders + values["cart_adds"] > n:
        raise ValueError("More orders and cart additions than events")
    if orders and not since <= elapsed <= span + since:
        raise ValueError("Last purchase outside the activity period")
    if orders == 0 and elapsed != LOOKBACK:
        raise ValueError("Use 60 for no purchase in the observation period")
    return values


def contributions(features):
    pred = current_model().predict(features)
    rows = []
    for field, delta in sorted(pred.contributions.items(), key=lambda pair: -abs(pair[1])):
        value = features[field]
        if field == "days_since_order" and value == LOOKBACK:
            value = "None"
        rows.append(
            {"name": LABELS[field], "value": value, "delta": f"{delta:+.3f}", "up": delta > 0}
        )
    return rows
