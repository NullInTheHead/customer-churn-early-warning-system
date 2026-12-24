"""Compare finite review lists without exposing visitor-level held-out data."""

from math import floor

import numpy as np

BUDGETS = (1, 5, 10, 20, 50, 100)


def capacity_table(labels, scores):
    """Sort a stable visitor ordering. Report unambiguous counts at every review budget."""
    if len(labels) != len(scores) or len(labels) == 0 or not np.isfinite(scores).all():
        raise ValueError("Supply one finite score per label")
    order = np.argsort(-scores, kind="stable")
    ranked = labels[order].cumsum()
    workload = []
    for percent in BUDGETS:
        limit = max(1, floor(len(labels) * percent / 100))
        inactive = int(ranked[limit - 1])
        workload.append(
            {
                "percent": percent,
                "reviewed": limit,
                "inactive": inactive,
                "returned": limit - inactive,
                "precision": round(100 * inactive / limit, 1),
                "recall": round(100 * inactive / int(ranked[-1]), 1) if ranked[-1] else 0,
            }
        )
    return workload
