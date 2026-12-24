"""Uncertainty in rankings for the same visitors, with fitted models held fixed."""

import numpy as np
from sklearn.metrics import roc_auc_score


def paired_intervals(labels, scores, *, seed, draws=2000):
    """Bootstrap visitors within outcome groups. Keep every model's prediction paired."""
    y = np.asarray(labels)
    if y.ndim != 1 or not np.array_equal(np.unique(y), [0, 1]):
        raise ValueError("Both binary outcomes are required")
    predictions = {key: np.asarray(values) for key, values in scores.items()}
    if not predictions or draws < 2:
        raise ValueError("Supply predictions and at least two draws")
    for pred in predictions.values():
        if pred.shape != y.shape or not np.isfinite(pred).all():
            raise ValueError("Supply one finite prediction per visitor per model")

    rng = np.random.default_rng(seed)
    groups = [np.flatnonzero(y == value) for value in (0, 1)]
    # The resampled groups have the same sizes and order on every draw.
    ordered_labels = y[np.concatenate(groups)]
    aucs = {name: np.empty(draws) for name in predictions}
    for i in range(draws):
        sample = np.concatenate(
            [rng.choice(group, size=len(group), replace=True) for group in groups]
        )
        for name, pred in predictions.items():
            aucs[name][i] = roc_auc_score(ordered_labels, pred[sample])

    def bounds(values):
        low, high = np.quantile(values, [0.025, 0.975])
        return {"low": float(low), "high": float(high)}

    # Subtract within each draw. Subtracting separate interval endpoints would
    # throw away the fact that both models were tested on the same visitors.
    names = list(predictions)
    return {
        "draws": draws,
        "seed": seed,
        "auc": {key: bounds(values) for key, values in aucs.items()},
        "differences": {
            f"{left}_minus_{right}": bounds(aucs[left] - aucs[right])
            for index, left in enumerate(names)
            for right in names[:index]
        },
    }
