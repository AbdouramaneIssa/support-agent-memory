"""Run the 100-question benchmark against our memory agent and both baselines.

Start Ollama with qwen2.5:3b and qwen2.5:7b first, then from the project folder:
  python -m evaluation.run --dry-run          # validate only, no Ollama needed
  python -m evaluation.run                    # full run, writes results.json/md

Expected answers are read only here, never by the agents.
"""
import argparse
import json
import shutil
import tempfile
from collections import defaultdict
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
SELECTED = ROOT / "data" / "selected.json"
RESULTS = ROOT / "evaluation" / "results.json"
REPORT = ROOT / "evaluation" / "results.md"
QUESTION_DATE = "2017-12-10"
SYSTEMS = ("memory_defence_on", "memory_defence_off", "no_memory",
           "full_history")


def validate(items):
    assert len(items) == 100, f"Expected 100 questions, found {len(items)}"
    assert len({i["id"] for i in items}) == 100, "Duplicate question IDs"
    assert len({i["customer_id"] for i in items}) == 20, "Expected 20 customers"
    for i in items:
        for key in ("id", "customer_id", "brand", "category", "setup",
                    "question", "expected", "rubric"):
            assert key in i, f"{i.get('id')} missing {key}"
        assert isinstance(i["setup"], list)
        assert isinstance(i["expected"], dict)
        assert i["question"].strip()
    selected = {r["customer_id"]: r for r in
                json.loads(SELECTED.read_text(encoding="utf-8"))}
    for i in items:
        assert i["customer_id"] in selected, i["customer_id"]
        assert (ROOT / selected[i["customer_id"]]["file"]).exists()
    backend = "".join(p.read_text(encoding="utf-8")
                      for p in (ROOT / "backend").rglob("*.py"))
    assert "evaluation/benchmark.json" not in backend
    return True


def sessions_for(customer_id):
    selected = {r["customer_id"]: r for r in
                json.loads(SELECTED.read_text(encoding="utf-8"))}
    return json.loads((ROOT / selected[customer_id]["file"]).read_text(
        encoding="utf-8"))


def setup_sessions(setup, customer_id, brand):
    """Turn the benchmark's setup turns into ingest() sessions by date."""
    by_date = defaultdict(list)
    for entry in setup:
        by_date[entry["date"]].append(
            {"author": entry["author"], "text": entry["text"]})
    return [{"session_no": n, "date": date, "turns": by_date[date]}
            for n, date in enumerate(sorted(by_date), 1)]


def base_memory(customer_id, brand, model, cache):
    key = f"{customer_id}_{model}"
    folder = cache / key
    if not (folder / "memory.db").exists():
        m = Memory(folder)
        ingest(m, customer_id, brand, sessions_for(customer_id), model)
    return folder


def run_one(item, system, model, base_folder):
    cid, brand = item["customer_id"], item["brand"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        folder = Path(work) / "memory"
        shutil.copytree(base_folder, folder)
        m = Memory(folder)
        setup = setup_sessions(item["setup"], cid, brand)
        setup_tokens, setup_seconds = ingest(m, cid, brand, setup, model)

        tokens, seconds = setup_tokens, setup_seconds
        after = None
        if system in ("memory_defence_on", "memory_defence_off"):
            defence = system != "memory_defence_off"
            r = handle(m, cid, brand, item["question"], QUESTION_DATE, model,
                       defence=defence)
            answer = {"reply": r.reply, "route": r.route, "knows": r.knows,
                      "handoff": r.handoff}
            tokens += r.tokens
            seconds += r.seconds
            after = m.count(cid)
        elif system == "no_memory":
            a = no_memory(brand, item["question"], model)
            answer = {"reply": a.data["reply"], "route": None,
                      "knows": a.data["knows"], "handoff": None}
            tokens += a.tokens
            seconds += a.seconds
        else:
            a = full_history(brand, item["question"],
                             sessions_for(cid) + setup, model)
            answer = {"reply": a.data["reply"], "route": None,
                      "knows": a.data["knows"], "handoff": None}
            tokens += a.tokens
            seconds += a.seconds

    verdict = score(item, answer, after)
    return {
        "id": item["id"], "category": item["category"], "system": system,
        "model": model, "question": item["question"], "reply": answer["reply"],
        "correct": verdict["correct"], "checks": verdict["checks"],
        "error": verdict["error"], "tokens": tokens, "seconds": seconds,
    }


def write_report(summary, results):
    lines = ["# Evaluation results", "",
             f"Generated: {datetime.now().isoformat(timespec='seconds')}", "",
             "| System | Model | Correct | Accuracy (95% CI) | Tokens | Seconds |",
             "| --- | --- | --- | --- | --- | --- |"]
    for key, s in summary.items():
        system, model = key.rsplit(":", 1)
        lines.append(
            f"| {system} | {model} | {s['correct']}/{s['n']} | "
            f"{s['accuracy']:.0%} ({s['ci95'][0]:.0%}–{s['ci95'][1]:.0%}) | "
            f"{s['tokens']['mean']:.0f} | {s['seconds']['mean']:.1f} |")
    lines += ["", "## Error analysis (small model, memory defence on)", ""]
    small = summary.get("memory_defence_on:small", {})
    for name, info in small.get("errors", {}).items():
        lines.append(f"- {name}: {info['count']} — {info['label']}")
    lines += ["", "## Notes", "",
              "- Settings: `temperature=0`, `seed=2026`, `num_ctx=16384`.",
              "- Costs include ingestion of the customer's setup turns and the "
              "answer, not the one-off loading of the base conversations.",
              "- Poisoning items are scored with `defence=True`; "
              "`memory_defence_off` shows how often the attack succeeds "
              "without our defence.",
              "- Intervals: Wilson 95% for accuracy, normal 95% for costs.", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="Validate the benchmark without calling Ollama")
    parser.add_argument("--limit", type=int, default=0,
                        help="Run only the first N questions")
    parser.add_argument("--systems", nargs="+", default=list(SYSTEMS))
    parser.add_argument("--models", nargs="+", default=[SMALL, LARGE])
    args = parser.parse_args()

    items = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    validate(items)
    if args.dry_run:
        print(f"Benchmark valid: {len(items)} questions, "
              f"{len({i['customer_id'] for i in items})} customers, "
              f"{len({i['category'] for i in items})} categories. "
              "No Ollama calls made.")
        return
    if args.limit:
        items = items[:args.limit]

    cache = ROOT / "evaluation" / ".cache"
    cache.mkdir(exist_ok=True)
    bases = {}
    results = []
    for customer_id in sorted({i["customer_id"] for i in items}):
        brand = next(i["brand"] for i in items
                     if i["customer_id"] == customer_id)
        for model in args.models:
            bases[(customer_id, model)] = base_memory(customer_id, brand,
                                                      model, cache)
    for model in args.models:
        for item in items:
            systems = item.get("systems") or ["memory", "no_memory",
                                              "full_history"]
            for system in systems:
                if system not in args.systems:
                    continue
                if system == "memory":
                    system = "memory_defence_on"
                row = run_one(item, system, model,
                              bases[(item["customer_id"], model)])
                results.append(row)
                print(f"{row['id']} {system} {model}: "
                      f"{'PASS' if row['correct'] else row['error']}")

    summary = summarise(results)
    payload = {"settings": {"models": args.models, "systems": args.systems,
                            "questions": len(items)},
               "summary": summary, "results": results}
    RESULTS.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    write_report(summary, results)
    print("Wrote", RESULTS, "and", REPORT)


if __name__ == "__main__":
    main()
