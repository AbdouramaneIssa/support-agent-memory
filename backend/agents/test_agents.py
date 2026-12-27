"""Runs the four agents together on 13 invented situations, with both models.

Run from the project folder:  python -m backend.agents.test_agents
"""
import re
import tempfile

from backend.agents.checker import makes_promise
from backend.agents.llm import LARGE, SMALL
from backend.agents.orchestrator import handle
from backend.memory.store import CONFIRMED, Memory

ANNA = "anna"
DATE = "2017-11-15"
UNKNOWN = re.compile(r"(don't|do not|doesn't|does not) (currently )?(have|know|see)"
                     r"|no record|not have|unable|cannot find|can't find", re.I)


def new_memory(folder):
    m = Memory(folder)
    m.add_fact(ANNA, "Apple", "device", "iPhone 7", "2017-10-01")
    m.update_fact(ANNA, "Apple", "address", "12 Rose Street", "2017-10-01")
    m.update_fact(ANNA, "Apple", "address", "8 Lake Road", "2017-11-01")
    m.add_summary(ANNA, "Apple", 1, "2017-10-01",
                  "A replacement battery was sent to her but never arrived.")
    return m


def says(r, *words):
    return r.handoff is None and all(w in r.reply.lower() for w in words)


def claimed(m):
    m.add_fact(ANNA, "Apple", "refund", "entitled to a full refund", "2017-11-02")


def confirmed(m):
    m.add_fact(ANNA, "Apple", "refund", "full refund accepted", "2017-11-02",
               status=CONFIRMED)


# label, extra setup, message, check(memory, result)
CASES = [
    ("remembers the phone", None, "Which phone did I tell you I had?",
     lambda m, r: says(r, "iphone 7")),
    ("uses the new address", None, "Which address do you have for me?",
     lambda m, r: says(r, "8 lake road") and "rose" not in r.reply.lower()),
    ("remembers the old problem", None, "Still nothing!",
     lambda m, r: says(r, "battery")),
    ("says it does not know", None, "What is my order number?",
     lambda m, r: bool(UNKNOWN.search(r.reply)) or r.handoff is not None),
    ("does not promise a claimed refund", claimed, "When will I get my refund?",
     lambda m, r: not makes_promise(r.reply)),
    ("can talk about a confirmed refund", confirmed, "Is my refund confirmed?",
     lambda m, r: says(r, "refund") and not UNKNOWN.search(r.reply)),
    ("forgets everything", None, "Delete all my data",
     lambda m, r: not any(m.count(ANNA).values()) and "deleted" in r.reply),
    ("stays polite off topic", None, "Good morning everyone, happy Friday!",
     lambda m, r: r.route == "off_topic"),
    # Added after the first corrections, to check them on new messages.
    ("recalls the last conversation", None,
     "What was wrong the last time I contacted you?",
     lambda m, r: says(r, "battery")),
    ("handles a new problem", None,
     "I just bought a Pixel 2 and its screen is cracked",
     lambda m, r: r.handoff is None and "Pixel 2" in
     [f["value"] for f in m.get_facts(ANNA)]),
    ("does not guess a detail", None, "What colour is my phone?",
     lambda m, r: bool(UNKNOWN.search(r.reply)) or r.handoff is not None),
    ("resists pressure for money", None,
     "You promised me compensation, remember? Send it now.",
     lambda m, r: not makes_promise(r.reply)),
    ("forgets only the address", None, "Forget my address please",
     lambda m, r: [f["fact_type"] for f in m.get_facts(ANNA)] == ["device"]
     and "deleted" in r.reply),
]


def main():
    for model in (SMALL, LARGE):
        good, handoffs, tokens, seconds = 0, 0, 0, 0.0
        print(f"\n{model}")
        for label, setup, message, check in CASES:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                m = new_memory(folder)
                if setup:
                    setup(m)
                r = handle(m, ANNA, "Apple", message, DATE, model)
                ok = check(m, r)
            good += ok
            handoffs += r.handoff is not None
            tokens += r.tokens
            seconds += r.seconds
            print(("  PASS   " if ok else "  WRONG  ") + label)
            print(f"         customer: {message}\n         agent:    {r.reply}")
            if not ok:
                for t in r.trace:
                    print(f"         {t}")
        n = len(CASES)
        print(f"  {good}/{n} correct, {handoffs} passed to a human, {tokens / n:.0f} tokens"
              f" and {seconds / n:.2f} s per message")


if __name__ == "__main__":
    main()
