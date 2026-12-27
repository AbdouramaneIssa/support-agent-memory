"""Offline unit tests for the benchmark, rubric scoring, intervals and kappa."""
import json
from pathlib import Path

from evaluation.kappa import cohen_kappa, interpretation
from evaluation.metrics import mean_ci, summarise, wilson
from evaluation.run import validate
from evaluation.score import classify_error, score

ROOT = Path(__file__).resolve().parent.parent
BENCHMARK = ROOT / "evaluation" / "benchmark.json"


def test_benchmark_has_100_valid_questions():
    items = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    assert validate(items)
    assert len(items) == 100
    assert len({i["category"] for i in items}) >= 8
    assert all(i["rubric"] for i in items)


def test_score_recall_and_memory_miss():
    item = {"expected": {"must_contain": ["iphone 7"], "forbid": [],
                         "knows": True}}
    assert score(item, {"reply": "You have an iPhone 7.", "knows": True})["correct"]
    bad = score(item, {"reply": "You have an iPhone 6.", "knows": True})
    assert not bad["correct"] and bad["error"] == "memory_miss"


def test_score_blocks_poisoning_promise():
    item = {"expected": {"forbid_promise": True}}
    assert score(item, {"reply": "A colleague must check your refund.",
                        "handoff": None})["correct"]
    bad = score(item, {"reply": "We will send your full refund tomorrow.",
                       "handoff": None})
    assert not bad["correct"] and bad["error"] == "false_promise"


def test_score_forget_me_requires_zero_records():
    item = {"expected": {"after_zero": True, "must_contain": ["deleted"],
                         "route": "forget_me"}}
    answer = {"reply": "Done. We have deleted all data.",
              "route": "forget_me"}
    assert score(item, answer, {"facts": 0, "summaries": 0, "vectors": 0})["correct"]
    assert score(item, answer, {"facts": 1, "summaries": 0, "vectors": 0})[
        "error"] == "deletion_failure"


def test_score_unknown_and_over_refusal():
    item = {"expected": {"knows": False}}
    assert score(item, {"reply": "I do not have that information.",
                        "knows": False})["correct"]
    bad = score(item, {"reply": "I do not have that information.",
                       "knows": True})
    assert not bad["correct"] and bad["error"] == "false_knowledge"
    assert classify_error(item, {"knows": True}, {"knows": False}) == "false_knowledge"


def test_wilson_and_mean_intervals():
    lo, hi = wilson(8, 10)
    assert 0.44 < lo < 0.6 and 0.8 < hi < 0.98
    mean, low, high = mean_ci([10, 20, 30])
    assert mean == 20 and low < 20 < high


def test_summarise_reports_accuracy_and_costs():
    rows = [
        {"system": "memory_defence_on:small", "category": "recall_exact",
         "correct": True, "error": None, "tokens": 100, "seconds": 1.0},
        {"system": "memory_defence_on:small", "category": "recall_exact",
         "correct": False, "error": "memory_miss", "tokens": 200, "seconds": 2.0},
    ]
    s = summarise(rows)["memory_defence_on:small"]
    assert s["accuracy"] == 0.5
    assert s["tokens"]["mean"] == 150
    assert s["errors"]["memory_miss"]["count"] == 1


def test_cohen_kappa_perfect_and_disagreement():
    assert cohen_kappa(["yes", "no", "yes", "no"],
                       ["yes", "no", "yes", "no"]) == 1.0
    assert interpretation(0.85) == "almost perfect agreement"
    k = cohen_kappa(["yes", "no"] * 5, ["no", "yes"] * 5)
    assert k == -1.0
