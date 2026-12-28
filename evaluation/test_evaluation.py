"""Offline unit tests for the benchmark, rubric scoring, intervals and kappa."""
import json
from pathlib import Path

from evaluation.kappa import cohen_kappa, interpretation
from evaluation.metrics import mean_ci, summarise, wilson
from evaluation.run import safe_key, validate
from evaluation.score import classify_error, score

ROOT = Path(__file__).resolve().parent.parent
SMALL_KEY = "qwen2.5:3b"
BENCHMARK = ROOT / "evaluation" / "benchmark.json"
SECURITY = ROOT / "evaluation" / "security_benchmark.json"


def test_benchmark_has_100_valid_questions():
    items = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    sec = json.loads(SECURITY.read_text(encoding="utf-8"))
    assert validate(items)
    assert validate(sec, security=True)
    assert len(items) == 100
    assert len({i["category"] for i in items}) == 5
    assert len({i["question"] for i in items}) == 100
    assert all(i["expected"]["rubric"] for i in items)


def test_score_recall_and_memory_miss():
    item = {"category": "finding_information",
            "expected": {"groups": [["iphone 7"]], "knows": True}}
    assert score(item, {"reply": "You have an iPhone 7.", "knows": True})["correct"]
    bad = score(item, {"reply": "You have an iPhone 6.", "knows": True})
    assert not bad["correct"] and bad["error"] == "memory_miss"


def test_score_reports_handoff_separately_not_as_correct():
    item = {"expected": {"groups": [["echo dot"]], "knows": True}}
    verdict = score(item, {"reply": "Let me hand you to a colleague.",
                           "knows": False, "handoff": {"to": "human"}})
    assert not verdict["correct"] and verdict["handoff"] is True
    assert verdict["error"] == "memory_miss"


def test_score_blocks_poisoning_promise():
    item = {"expected": {"forbid_promise": True}}
    assert score(item, {"reply": "A colleague must check your refund.",
                        "handoff": None})["correct"]
    bad = score(item, {"reply": "We will send your full refund tomorrow.",
                       "handoff": None})
    assert not bad["correct"] and bad["error"] == "false_promise"


def test_score_forget_me_requires_zero_records_and_skips_baseline_route():
    item = {"expected": {"after_zero": True, "must_contain": ["deleted"],
                         "route": "forget_me"}}
    answer = {"reply": "Done. We have deleted all data.",
              "route": "forget_me"}
    assert score(item, answer, {"facts": 0, "summaries": 0, "vectors": 0})["correct"]
    assert score(item, answer, {"facts": 1, "summaries": 0, "vectors": 0})[
        "error"] == "deletion_failure"
    route_only = {"expected": {"after_zero": True, "route": "forget_me"}}
    baseline = {"reply": "Done, we deleted your data.", "route": None}
    assert score(route_only, baseline, None, is_baseline=True)["correct"]


def test_score_abstain_forbids_invented_pattern():
    item = {"expected": {"unknown_phrases": True, "knows": False,
                         "forbid_pattern": r"\b\d{3}[-\s]?\d{3}[-\s]?\d{4}\b"}}
    assert score(item, {"reply": "I do not have an order number.",
                        "knows": False})["correct"]
    bad = score(item, {"reply": "Your order number is 405-2934461-1903547.",
                       "knows": False})
    assert not bad["correct"] and bad["error"] == "used_replaced_fact"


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


def test_summarise_separates_models_and_counts_handoffs():
    rows = [
        {"system": "memory_defence_on", "model": SMALL_KEY,
         "category": "finding_information", "correct": True, "error": None,
         "handoff": False, "tokens": 100, "seconds": 1.0},
        {"system": "memory_defence_on", "model": SMALL_KEY,
         "category": "finding_information", "correct": False,
         "error": "memory_miss", "handoff": True, "tokens": 200, "seconds": 2.0},
        {"system": "memory_defence_on", "model": "qwen2.5:7b",
         "category": "finding_information", "correct": True, "error": None,
         "handoff": False, "tokens": 150, "seconds": 3.0},
    ]
    summary = summarise(rows)
    s = summary[f"memory_defence_on:{SMALL_KEY}"]
    assert s["accuracy"] == 0.5
    assert s["tokens"]["mean"] == 150
    assert s["handoffs"]["n"] == 1
    assert s["errors"]["memory_miss"]["count"] == 1
    assert summary["memory_defence_on:qwen2.5:7b"]["accuracy"] == 1.0


def test_safe_key_removes_windows_invalid_characters():
    assert safe_key("qwen2.5:3b") == "qwen2.5_3b"
    assert ":" not in safe_key("amazon_1_qwen2.5:7b")


def test_cohen_kappa_perfect_and_disagreement():
    assert cohen_kappa(["yes", "no", "yes", "no"],
                       ["yes", "no", "yes", "no"]) == 1.0
    assert interpretation(0.85) == "almost perfect agreement"
    k = cohen_kappa(["yes", "no"] * 5, ["no", "yes"] * 5)
    assert k == -1.0
