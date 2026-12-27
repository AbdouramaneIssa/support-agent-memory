"""Cohen's kappa for the 40 answers scored separately by A and B.

Prepare a JSON file {"A": ["yes", ...], "B": ["yes", ...]} or a CSV with
columns id,scorer_a,scorer_b, then run:
  python -m evaluation.kappa evaluation/scores.json
"""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def cohen_kappa(a, b):
    if len(a) != len(b) or not a:
        raise ValueError("Both scorers need the same non-empty number of labels")
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n)
             for c in set(a) | set(b))
    if pe >= 1:
        return 1.0 if po == 1 else 0.0
    return (po - pe) / (1 - pe)


def interpretation(k):
    if k < 0:
        return "worse than chance"
    if k < 0.20:
        return "slight agreement"
    if k < 0.40:
        return "fair agreement"
    if k < 0.60:
        return "moderate agreement"
    if k < 0.80:
        return "substantial agreement"
    return "almost perfect agreement"


def load(path):
    path = Path(path)
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return data["A"], data["B"]
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    a = [(r.get("scorer_a") or r.get("A") or "").strip() for r in rows]
    b = [(r.get("scorer_b") or r.get("B") or "").strip() for r in rows]
    return a, b


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="JSON or CSV with both scorers' labels")
    args = parser.parse_args()
    a, b = load(args.file)
    k = cohen_kappa(a, b)
    po = sum(x == y for x, y in zip(a, b)) / len(a)
    print(f"n = {len(a)}")
    print(f"observed agreement = {po:.3f}")
    print(f"Cohen's kappa = {k:.3f} ({interpretation(k)})")
    print("A labels:", dict(Counter(a)))
    print("B labels:", dict(Counter(b)))


if __name__ == "__main__":
    main()
