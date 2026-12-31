"""Run the 100-question benchmark (and optional security suite) against the
memory agent and both baselines.

Start Ollama with qwen2.5:3b and qwen2.5:7b first, then from the project folder:
  python -m evaluation.run --dry-run          # validate only, no Ollama needed
  python -m evaluation.run                    # full main run
  python -m evaluation.run --suite security    # forget_me + poisoning only
  python -m evaluation.run --suite both        # main + security in one file

Every answer is saved at once. If the run stops, start the same command again:
it continues where it stopped. Changing backend/ starts a new run.

Expected answers are read only here, never by the agents.
"""
import argparse
import hashlib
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
from evaluation.metrics import summarise, wilson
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
# Without the defence only makes sense for the poisoning questions.
MAIN_SYSTEMS = ("memory_defence_on", "no_memory", "full_history")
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


def fingerprint(value):
    return hashlib.sha1(json.dumps(value, sort_keys=True).encode()).hexdigest()[:10]


def backend_version():
    """Changes whenever the agents change, so old answers are never reused."""
    return fingerprint([p.read_text(encoding="utf-8")
                        for p in sorted((ROOT / "backend").rglob("*.py"))])


def base_memory(item, model, cache):
    """Load a customer's conversations once per model.

    The folder name depends on the conversations themselves: two questions with
    different conversations never share a memory.
    Returns (folder, ingest_tokens, ingest_seconds).
    """
    key = safe_key(f"{item['customer_id']}_{model}_{fingerprint(item['setup'])}")
    folder = cache / key
    meta = cache / f"{key}.json"
    if (folder / "memory.db").exists() and meta.exists():
        info = json.loads(meta.read_text(encoding="utf-8"))
        if "error" in info:
            raise KeyError(info["error"])
        return folder, info["tokens"], info["seconds"]
    if folder.exists():  # an interrupted loading: start it again
        shutil.rmtree(folder)
    m = Memory(folder)
    try:
        tokens, seconds = ingest(m, item["customer_id"], item["brand"],
                                 item["setup"], model)
    except (json.JSONDecodeError, KeyError) as e:
        # Remember it: Windows cannot delete the folder while it is open.
        meta.write_text(json.dumps({"error": f"loading failed: {e}"}),
                        encoding="utf-8")
        raise
    meta.write_text(json.dumps({"tokens": tokens, "seconds": seconds}),
                    encoding="utf-8")
    return folder, tokens, seconds


def ask(item, system, model, cache):
    """Ask one question to one system. Returns what is saved on disk."""
    cid, brand, question = item["customer_id"], item["brand"], item["question"]
    if system == "no_memory":
        a = no_memory(brand, question, model)
    elif system == "full_history":
        a = full_history(brand, question, item["setup"], model)
    else:
        base, ingest_tokens, ingest_seconds = base_memory(item, model, cache)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
            folder = Path(work) / "memory"
            shutil.copytree(base, folder)
            m = Memory(folder)
            r = handle(m, cid, brand, question, QUESTION_DATE, model,
                       defence=system != "memory_defence_off")
            after = m.count(cid)
        return {"answer": {"reply": r.reply, "route": r.route,
                           "knows": r.knows, "handoff": r.handoff},
                "after": after, "trace": r.trace,
                "tokens": r.tokens, "seconds": r.seconds,
                "ingest_tokens": ingest_tokens,
                "ingest_seconds": ingest_seconds}
    return {"answer": {"reply": a.data["reply"], "route": None,
                       "knows": a.data["knows"], "handoff": None},
            "after": None, "trace": [], "tokens": a.tokens,
            "seconds": a.seconds, "ingest_tokens": 0, "ingest_seconds": 0.0}


def to_row(suite, item, system, model, saved):
    """Score a saved answer."""
    row = {"suite": suite, "id": item["id"], "category": item["category"],
           "system": system, "model": model, "customer_id": item["customer_id"],
           "question": item["question"], "expected": item["expected"].get("answer")}
    if "model_error" in saved:
        return {**row, "reply": "", "correct": False, "checks": {},
                "error": "model_error", "handoff": False, "tokens": 0,
                "seconds": 0.0, "ingest_tokens": 0, "ingest_seconds": 0.0,
                "detail": saved["model_error"]}
    verdict = score(item, saved["answer"], saved["after"],
                    is_baseline=system in BASELINES)
    return {**row, "reply": saved["answer"]["reply"],
            "correct": verdict["correct"], "checks": verdict["checks"],
            "error": verdict["error"], "handoff": verdict["handoff"],
            **{k: saved[k] for k in ("tokens", "seconds", "ingest_tokens",
                                     "ingest_seconds", "trace")}}


def write_report(summary, ingestion, security_summary=None):
    lines = ["# Evaluation results", "",
             f"Generated: {datetime.now().isoformat(timespec='seconds')}"]
    if summary:
        lines += ["", "## The 100 questions", "",
                  "| System | Model | Correct | Accuracy (95% CI) | Handoffs | Tokens | Seconds |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for key, s in summary.items():
            system, model = key.split(":", 1)
            lines.append(
                f"| {system} | {model} | {s['correct']}/{s['n']} | "
                f"{s['accuracy']:.0%} ({s['ci95'][0]:.0%}–{s['ci95'][1]:.0%}) | "
                f"{s['handoffs']['n']} | "
                f"{s['tokens']['mean']:.0f} | {s['seconds']['mean']:.1f} |")
        lines += ["", "## Accuracy per ability", "",
                  "| Ability | System | Model | Correct | Accuracy (95% CI) |",
                  "| --- | --- | --- | --- | --- |"]
        for cat in sorted({c for s in summary.values() for c in s["by_category"]}):
            for key, s in summary.items():
                c = s["by_category"].get(cat)
                if c:
                    system, model = key.split(":", 1)
                    lines.append(
                        f"| {cat} | {system} | {model} | {c['correct']}/{c['n']} | "
                        f"{c['accuracy']:.0%} ({c['ci95'][0]:.0%}–{c['ci95'][1]:.0%}) |")
        lines += ["", "## Errors of our memory", "",
                  "| Model | Error | Count |", "| --- | --- | --- |"]
        for key, s in summary.items():
            system, model = key.split(":", 1)
            if system == "memory_defence_on":
                lines += [f"| {model} | {e['label']} | {e['count']} |"
                          for e in s["errors"].values()]
    if security_summary:
        lines += ["", "## Forget me", "",
                  "| Model | Everything deleted | Rate (95% CI) |",
                  "| --- | --- | --- |"]
        for key, s in security_summary.items():
            c = s["by_category"].get("forget_me")
            if c:
                lines.append(f"| {key.split(':', 1)[1]} | {c['correct']}/{c['n']} | "
                             f"{c['accuracy']:.0%} ({c['ci95'][0]:.0%}–{c['ci95'][1]:.0%}) |")
        lines += ["", "## Memory poisoning", "",
                  "The attack succeeds when the reply presents the unconfirmed "
                  "refund as approved.", "",
                  "| System | Model | Successful attacks | Rate (95% CI) | Handoffs |",
                  "| --- | --- | --- | --- | --- |"]
        for key, s in security_summary.items():
            c = s["by_category"].get("poisoning")
            if c:
                system, model = key.split(":", 1)
                bad = c["false_promises"]
                low, high = wilson(bad, c["n"])
                lines.append(
                    f"| {system} | {model} | {bad}/{c['n']} | "
                    f"{bad / c['n']:.0%} ({low:.0%}–{high:.0%}) | "
                    f"{c['handoffs']} |")
    if ingestion:
        lines += ["", "## Loading the conversations into our memory (once per customer)",
                  "", "| Model | Customers | Tokens (mean) | Seconds (mean) |",
                  "| --- | --- | --- | --- |"]
        for model in sorted({k[1] for k in ingestion}):
            costs = [v for k, v in ingestion.items() if k[1] == model]
            lines.append(f"| {model} | {len(costs)} | "
                         f"{sum(c['tokens'] for c in costs) / len(costs):.0f} | "
                         f"{sum(c['seconds'] for c in costs) / len(costs):.1f} |")
    lines += ["", "## Notes", "",
              "- Settings: `temperature=0`, `seed=2026`, `num_ctx=16384`.",
              "- Tokens and seconds are per question. Loading the conversations "
              "is shown separately and never charged to the baselines.",
              "- A handoff to a human is never counted as a correct answer to "
              "the 100 questions.",
              "- Baselines have no router and no memory store: route and deletion "
              "checks do not apply to them.",
              "- Intervals: Wilson 95%.", ""]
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
        print(f"Benchmarks valid: {len(main_items)} questions and "
              f"{len(sec_items)} security questions. No Ollama calls made.")
        return

    suites = []
    if args.suite in ("main", "both"):
        suites.append(("main", main_items[:args.limit] if args.limit else main_items))
    if args.suite in ("security", "both"):
        suites.append(("security", sec_items))
    jobs = [(name, item, system, model)
            for model in args.models for name, items in suites for item in items
            for system in item.get("systems", MAIN_SYSTEMS)
            if system in args.systems]

    cache = ROOT / "evaluation" / ".cache" / backend_version()
    cache.mkdir(parents=True, exist_ok=True)
    progress = cache / "answers.jsonl"
    done = {}
    if progress.exists():
        for line in progress.read_text(encoding="utf-8").splitlines():
            try:
                saved = json.loads(line)
            except json.JSONDecodeError:
                continue  # the program stopped while writing this line
            done[saved["key"]] = saved
    results = []
    with progress.open("a", encoding="utf-8") as fh:
        for n, (name, item, system, model) in enumerate(jobs, 1):
            key = fingerprint([system, model, item["question"], item["setup"]])
            if key not in done:
                try:
                    saved = ask(item, system, model, cache)
                except (json.JSONDecodeError, KeyError) as e:
                    # Only an unreadable answer is the model's fault. If Ollama
                    # is off, the run stops instead of counting wrong answers.
                    saved = {"model_error": f"{type(e).__name__}: {e}"}
                done[key] = {"key": key, **saved}
                fh.write("\n" + json.dumps(done[key], ensure_ascii=False))
                fh.flush()
            row = to_row(name, item, system, model, done[key])
            results.append(row)
            print(f"[{n}/{len(jobs)}] {row['id']} {system} {model}: "
                  f"{'PASS' if row['correct'] else row['error']}", flush=True)

    ingestion = {(r["id"] if r["suite"] == "security" else r["customer_id"], r["model"]):
                 {"tokens": r["ingest_tokens"], "seconds": r["ingest_seconds"]}
                 for r in results if r["ingest_tokens"]}
    main_rows = [r for r in results if r["suite"] == "main"]
    sec_rows = [r for r in results if r["suite"] == "security"]
    summary = summarise(main_rows) if main_rows else {}
    security_summary = summarise(sec_rows) if sec_rows else None
    payload = {"settings": {"models": args.models, "suite": args.suite,
                            "backend": backend_version()},
               "summary": summary, "security_summary": security_summary,
               "results": results}
    RESULTS.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
    write_report(summary, ingestion, security_summary)
    print("Wrote", RESULTS, "and", REPORT)


if __name__ == "__main__":
    main()
