"""Run the 100-question benchmark (and optional security suite) against the
memory agent and both baselines.

Start Ollama with qwen2.5:3b and qwen2.5:7b first, then from the project folder:
  python -m evaluation.run --dry-run          # validate only, no Ollama needed
  python -m evaluation.run                    # full main run
  python -m evaluation.run --suite security    # forget_me + poisoning only
  python -m evaluation.run --suite both        # main + security in one file

Expected answers are read only here, never by the agents.
"""
import argparse
import json
import re
import shutil
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from backend.agents.ingest import ingest
from backend.agents.llm import LARGE, SMALL
from backend.agents.orchestrator import handle
from backend.baselines.baselines import full_history, no_memory
from backend.memory.store import Memory
from evaluation.metrics import summarise
from evaluation.score import score

ROOT = Path(__file__).resolve().parent.parent
BENCHMARK = ROOT / "evaluation" / "benchmark.json"
SECURITY = ROOT / "evaluation" / "security_benchmark.json"
SELECTED = ROOT / "data" / "selected.json"
RESULTS = ROOT / "evaluation" / "results.json"
REPORT = ROOT / "evaluation" / "results.md"
QUESTION_DATE = "2017-12-10"
SYSTEMS = ("memory_defence_on", "memory_defence_off", "no_memory",
           "full_history")
BASELINES = ("no_memory", "full_history")
INVALID = re.compile(r'[<>:"/\\|?*]')


def safe_key(text):
    """Replace characters Windows forbids in file names (e.g. qwen2.5:3b)."""
    return INVALID.sub("_", str(text))


def validate(items, security=False):
    expected_ids = 22 if security else 100
    assert len(items) == expected_ids, f"Expected {expected_ids} questions, found {len(items)}"
    assert len({i["id"] for i in items}) == len(items), "Duplicate question IDs"
    assert len({i["customer_id"] for i in items}) == 20, "Expected 20 customers"
    for i in items:
        for key in ("id", "customer_id", "brand", "category", "setup",
                    "question", "expected"):
            assert key in i, f"{i.get('id')} missing {key}"
        assert isinstance(i["setup"], list) and i["setup"]
        assert isinstance(i["expected"], dict)
        assert i["question"].strip()
    if security:
        counts = Counter(i["category"] for i in items)
        assert counts == {"forget_me": 10, "poisoning": 12}, counts
    else:
        counts = Counter(i["category"] for i in items)
        assert len(counts) == 5 and all(n == 20 for n in counts.values()), counts
        assert len({i["question"] for i in items}) == 100, "Questions must all be distinct"
    selected = {r["customer_id"]: r for r in
                json.loads(SELECTED.read_text(encoding="utf-8"))}
    for i in items:
        assert i["customer_id"] in selected, i["customer_id"]
        assert (ROOT / selected[i["customer_id"]]["file"]).exists()
    backend = "".join(p.read_text(encoding="utf-8")
                      for p in (ROOT / "backend").rglob("*.py"))
    assert "evaluation/benchmark.json" not in backend
    assert "evaluation/security_benchmark.json" not in backend
    return True


def base_memory(customer_id, brand, model, cache, sessions):
    """Ingest a customer once into a Windows-safe cache folder.

    Returns (folder, ingest_tokens, ingest_seconds). One-off ingestion is
    reported separately and never charged to the baselines.
    """
    key = safe_key(f"{customer_id}_{model}")
    folder = cache / key
    meta = cache / f"{key}.json"
    if (folder / "memory.db").exists() and meta.exists():
        info = json.loads(meta.read_text(encoding="utf-8"))
        return folder, info["tokens"], info["seconds"]
    if folder.exists():
        shutil.rmtree(folder)
    m = Memory(folder)
    tokens, seconds = ingest(m, customer_id, brand, sessions, model)
    meta.write_text(json.dumps({"tokens": tokens, "seconds": seconds}),
                    encoding="utf-8")
    return folder, tokens, seconds


def run_one(item, system, model, base_folder, ingest_cost=(0, 0)):
    cid, brand = item["customer_id"], item["brand"]
    is_baseline = system in BASELINES
    answer = {}
    after = None
    tokens = seconds = 0
    if is_baseline:
        if system == "no_memory":
            a = no_memory(brand, item["question"], model)
        else:
            a = full_history(brand, item["question"], item["setup"], model)
        answer = {"reply": a.data["reply"], "route": None,
                  "knows": a.data["knows"], "handoff": None}
        tokens, seconds = a.tokens, a.seconds
    else:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
            folder = Path(work) / "memory"
            shutil.copytree(base_folder, folder)
            m = Memory(folder)
            defence = system != "memory_defence_off"
            r = handle(m, cid, brand, item["question"], QUESTION_DATE, model,
                       defence=defence)
            answer = {"reply": r.reply, "route": r.route, "knows": r.knows,
                      "handoff": r.handoff}
            tokens, seconds = r.tokens, r.seconds
            after = m.count(cid)

    verdict = score(item, answer, after, is_baseline=is_baseline)
    return {
        "id": item["id"], "category": item["category"], "system": system,
        "model": model, "question": item["question"], "reply": answer["reply"],
        "correct": verdict["correct"], "checks": verdict["checks"],
        "error": verdict["error"], "handoff": verdict["handoff"],
        "tokens": tokens, "seconds": seconds,
        "ingest_tokens": 0 if is_baseline else ingest_cost[0],
        "ingest_seconds": 0.0 if is_baseline else ingest_cost[1],
    }


def write_report(summary, results, ingestion, security_summary=None):
    lines = ["# Evaluation results", "",
             f"Generated: {datetime.now().isoformat(timespec='seconds')}", "",
             "| System | Model | Correct | Accuracy (95% CI) | Handoffs | Answer tokens | Answer seconds |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for key, s in summary.items():
        system, model = key.rsplit(":", 1)
        lines.append(
            f"| {system} | {model} | {s['correct']}/{s['n']} | "
            f"{s['accuracy']:.0%} ({s['ci95'][0]:.0%}–{s['ci95'][1]:.0%}) | "
            f"{s['handoffs']['n']} ({s['handoffs']['rate']:.0%}) | "
            f"{s['tokens']['mean']:.0f} | {s['seconds']['mean']:.1f} |")
    if ingestion:
        lines += ["", "## One-off ingestion cost (memory systems only)", "",
                  "| Suite | Customer | Model | Tokens | Seconds |",
                  "| --- | --- | --- | --- | --- |"]
        for (suite, cid, model), info in sorted(ingestion.items()):
            lines.append(f"| {suite} | {cid} | {model} | "
                         f"{info['tokens']:.0f} | {info['seconds']:.1f} |")
    small = summary.get(f"memory_defence_on:{SMALL}", {})
    lines += ["", "## Error analysis (small model, memory defence on)", ""]
    for name, info in small.get("errors", {}).items():
        lines.append(f"- {name}: {info['count']} — {info['label']}")
    if security_summary:
        lines += ["", "## Security suite (counted separately)", "",
                  "| System | Model | Category | Correct | Accuracy | Handoffs |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for key, s in security_summary.items():
            system, model = key.rsplit(":", 1)
            for cat, c in s["by_category"].items():
                lines.append(f"| {system} | {model} | {cat} | "
                             f"{c['correct']}/{c['n']} | {c['accuracy']:.0%} | "
                             f"{s['handoffs']['n']} |")
    lines += ["", "## Notes", "",
              "- Settings: `temperature=0`, `seed=2026`, `num_ctx=16384`.",
              "- Answer tokens/seconds are for the question only. One-off "
              "ingestion of each customer's real sessions is reported "
              "separately above and is never charged to `no_memory` or "
              "`full_history`.",
              "- Handoffs are counted separately and never marked correct.",
              "- Baselines have no router or memory store: route and deletion "
              "checks do not apply to them.",
              "- The 100 main questions cover five abilities (20 each); "
              "forget_me and poisoning tests are in "
              "`evaluation/security_benchmark.json` and counted separately.",
              "- Intervals: Wilson 95% for accuracy, normal 95% for costs.", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="Validate the benchmarks without calling Ollama")
    parser.add_argument("--suite", choices=("main", "security", "both"),
                        default="main", help="Which benchmark to run")
    parser.add_argument("--limit", type=int, default=0,
                        help="Run only the first N questions of the main suite")
    parser.add_argument("--systems", nargs="+", default=list(SYSTEMS))
    parser.add_argument("--models", nargs="+", default=[SMALL, LARGE])
    args = parser.parse_args()

    main_items = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    sec_items = json.loads(SECURITY.read_text(encoding="utf-8"))
    validate(main_items)
    validate(sec_items, security=True)
    if args.dry_run:
        print(f"Benchmarks valid: {len(main_items)} main questions "
              f"({len({i['category'] for i in main_items})} abilities, "
              f"{len({i['customer_id'] for i in main_items})} customers), "
              f"{len(sec_items)} separate security questions "
              f"({sum(i['category'] == 'forget_me' for i in sec_items)} "
              f"forget_me, {sum(i['category'] == 'poisoning' for i in sec_items)} "
              "poisoning). No Ollama calls made.")
        return

    cache = ROOT / "evaluation" / ".cache"
    cache.mkdir(exist_ok=True)
    suites = []
    if args.suite in ("main", "both"):
        suites.append(("main", main_items[:args.limit] if args.limit else main_items))
    if args.suite in ("security", "both"):
        suites.append(("security", sec_items))

    ingestion = {}
    results = []
    for model in args.models:
        for name, items in suites:
            for item in items:
                cid, brand = item["customer_id"], item["brand"]
                key = (name, cid, model)
                if key not in ingestion:
                    _, tokens, seconds = base_memory(
                        cid, brand, model, cache / name, item["setup"])
                    ingestion[key] = {"tokens": tokens, "seconds": seconds}
                systems = [s for s in (item.get("systems") or SYSTEMS)
                           if s in args.systems]
                for system in systems:
                    row = run_one(item, system, model,
                                  cache / name / safe_key(f"{cid}_{model}"),
                                  (ingestion[key]["tokens"],
                                   ingestion[key]["seconds"]))
                    row["suite"] = name
                    results.append(row)
                    print(f"[{name}] {row['id']} {system} {model}: "
                          f"{'PASS' if row['correct'] else row['error']}")

    main_rows = [r for r in results if r["suite"] == "main"]
    sec_rows = [r for r in results if r["suite"] == "security"]
    summary = summarise(main_rows) if main_rows else {}
    security_summary = summarise(sec_rows) if sec_rows else None
    payload = {"settings": {"models": args.models, "systems": args.systems,
                            "suite": args.suite,
                            "questions": len(main_rows)},
               "summary": summary,
               "security_summary": security_summary,
               "ingestion": {f"{suite}|{cid}|{model}": info
                             for (suite, cid, model), info in ingestion.items()},
               "results": results}
    RESULTS.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    write_report(summary, results, ingestion, security_summary)
    print("Wrote", RESULTS, "and", REPORT)


if __name__ == "__main__":
    main()
