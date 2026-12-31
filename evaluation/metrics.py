"""Confidence intervals and summary statistics for the evaluation results."""
import math
import statistics
from collections import Counter

from evaluation.score import ERROR_LABELS


def wilson(correct, total, z=1.96):
    """95% Wilson score interval for a proportion (better than normal near 0/1)."""
    if total == 0:
        return (0.0, 0.0)
    p = correct / total
    den = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / den
    half = (z / den) * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return (max(0.0, centre - half), min(1.0, centre + half))


def mean_ci(values, z=1.96):
    """Mean and 95% normal interval for tokens or seconds."""
    if not values:
        return (0.0, 0.0, 0.0)
    mean = statistics.mean(values)
    if len(values) < 2:
        return (mean, mean, mean)
    half = z * statistics.stdev(values) / math.sqrt(len(values))
    return (mean, mean - half, mean + half)


def summarise(rows):
    """rows: list of scored evaluation records. Returns a report dict keyed by system:model."""
    out = {}
    by_system = {}
    for r in rows:
        key = f"{r['system']}:{r.get('model', '')}"
        by_system.setdefault(key, []).append(r)
    for key, items in sorted(by_system.items()):
        correct = sum(1 for r in items if r["correct"])
        lo, hi = wilson(correct, len(items))
        t_mean, t_lo, t_hi = mean_ci([r["tokens"] for r in items])
        s_mean, s_lo, s_hi = mean_ci([r["seconds"] for r in items])
        ingest = [r["ingest_tokens"] for r in items if "ingest_tokens" in r]
        ingest_seconds = [r["ingest_seconds"] for r in items
                          if "ingest_seconds" in r]
        i_mean, i_lo, i_hi = mean_ci(ingest)
        is_mean, is_lo, is_hi = mean_ci(ingest_seconds)
        handoffs = sum(1 for r in items if r.get("handoff"))
        errors = Counter(r["error"] for r in items if r["error"])
        by_cat = {}
        for cat in sorted({r["category"] for r in items}):
            sub = [r for r in items if r["category"] == cat]
            c = sum(1 for r in sub if r["correct"])
            clo, chi = wilson(c, len(sub))
            by_cat[cat] = {"n": len(sub), "correct": c, "accuracy": c / len(sub),
                           "false_promises": sum(1 for r in sub
                                                 if r["error"] == "false_promise"),
                           "handoffs": sum(1 for r in sub if r.get("handoff")),
                           "ci95": [clo, chi]}
        out[key] = {
            "n": len(items), "correct": correct,
            "accuracy": correct / len(items), "ci95": [lo, hi],
            "handoffs": {"n": handoffs, "rate": handoffs / len(items)},
            "tokens": {"mean": t_mean, "ci95": [t_lo, t_hi]},
            "seconds": {"mean": s_mean, "ci95": [s_lo, s_hi]},
            "ingest_tokens": {"mean": i_mean, "ci95": [i_lo, i_hi]},
            "ingest_seconds": {"mean": is_mean, "ci95": [is_lo, is_hi]},
            "errors": {k: {"count": v, "label": ERROR_LABELS.get(k, k)}
                       for k, v in errors.most_common()},
            "by_category": by_cat,
        }
    return out
