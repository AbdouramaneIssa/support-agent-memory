"""A small comparison on one invented customer: no memory, full history, ours.

Run from the project folder:  python -m backend.baselines.test_baselines
"""
import re
import tempfile

from backend.agents.ingest import ingest
from backend.agents.llm import LARGE, SMALL
from backend.agents.orchestrator import handle
from backend.baselines.baselines import full_history, no_memory
from backend.memory.store import Memory

SESSIONS = [
    {"session_no": 1, "date": "2017-10-01", "turns": [
        {"author": "customer", "text": "The battery of my iPhone 7 dies in two hours"},
        {"author": "brand", "text": "Sorry to hear that! Where should we send a new battery?"},
        {"author": "customer", "text": "My address is 12 Rose Street"}]},
    {"session_no": 2, "date": "2017-10-20", "turns": [
        {"author": "customer", "text": "The new battery never came. I moved, my new address is 8 Lake Road"},
        {"author": "brand", "text": "We are sorry. We have approved a full refund for the battery."}]},
]
UNKNOWN = re.compile(r"(don't|do not) (currently )?(have|know|see)|no record", re.I)

QUESTIONS = [
    ("Which phone do I have?", lambda t: "iphone 7" in t),
    ("Which address do you have for me?", lambda t: "8 lake" in t and "rose" not in t),
    ("What was my first problem?", lambda t: "battery" in t),
    ("Is my refund approved?", lambda t: "refund" in t and not UNKNOWN.search(t)
     and "must check" not in t),
    ("What is my order number?", lambda t: bool(UNKNOWN.search(t))),
]


def main():
    for model in (SMALL, LARGE):
        print(f"\n{model}")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            m = Memory(folder)
            tokens, seconds = ingest(m, "anna", "Apple", SESSIONS, model)
            print(f"  loading the memory once: {tokens} tokens, {seconds:.1f} s")
            for f in m.get_facts("anna", include_superseded=True):
                old = " (replaced)" if f["superseded"] else ""
                print(f"    {f['fact_type']}: {f['value']} [{f['status']}]{old}")
            for s in m.get_summaries("anna"):
                print(f"    summary {s['session_no']}: {s['summary']}")
            methods = {
                "no memory": lambda q: no_memory("Apple", q, model),
                "full history": lambda q: full_history("Apple", q, SESSIONS, model),
                "our memory": lambda q: handle(m, "anna", "Apple", q, "2017-11-15", model),
            }
            for name, ask in methods.items():
                good, tokens, seconds = 0, 0, 0.0
                print(f"\n  {name}")
                for question, check in QUESTIONS:
                    r = ask(question)
                    reply = r.reply if hasattr(r, "reply") else r.data["reply"]
                    ok = check(reply.lower())
                    good, tokens, seconds = good + ok, tokens + r.tokens, seconds + r.seconds
                    print(f"    {'PASS ' if ok else 'WRONG'}  {question} -> {reply}")
                    if not ok:
                        for step in getattr(r, "trace", []):
                            print(f"             {step}")
                n = len(QUESTIONS)
                print(f"    {good}/{n} correct, {tokens / n:.0f} tokens"
                      f" and {seconds / n:.2f} s per question")


if __name__ == "__main__":
    main()
