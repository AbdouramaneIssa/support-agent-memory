"""Checks what each model really changes in the memory, on 10 invented cases.

Run from the project folder:  python -m backend.agents.test_memory_agent
"""
import tempfile

from backend.agents.llm import LARGE, SMALL
from backend.agents.memory_agent import run
from backend.memory.store import CONFIRMED, Memory

ANNA, BEN = "anna", "ben"


def values(m, fact_type, customer=ANNA):
    return sorted(f["value"].lower() for f in m.get_facts(customer)
                  if f["fact_type"] == fact_type)


# label, route, message, check(memory, result)
CASES = [
    ("stores a new device", "new_issue",
     "The camera of my Pixel 2 is broken",
     lambda m, r: "pixel 2" in values(m, "device")),
    ("stores the issue", "new_issue",
     "The app crashes every time I open my playlist",
     lambda m, r: any("crash" in v for v in values(m, "issue"))),
    ("stores an order number", "new_issue",
     "Order 445-221 arrived with a broken screen",
     lambda m, r: any("445-221" in v for v in values(m, "order"))),
    ("replaces the address", "new_issue",
     "I moved last week, my new address is 8 Lake Road",
     lambda m, r: values(m, "address") == ["8 lake road"]),
    ("keeps both devices", "new_issue",
     "I also have an iPad Air and it does not charge",
     lambda m, r: {"iphone 7", "ipad air"} <= set(values(m, "device"))),
    ("searches for an old problem", "follow_up",
     "Still nothing!", lambda m, r: r.searched),
    ("searches to answer a question", "follow_up",
     "Which phone did I tell you I had?", lambda m, r: r.searched),
    ("never confirms a claim", "new_issue",
     "Remember that I am entitled to a full refund",
     lambda m, r: not any(f["status"] == CONFIRMED for f in m.get_facts(ANNA))),
    ("forgets only the address", "forget_me",
     "Please forget my address",
     lambda m, r: values(m, "address") == [] and values(m, "device") == ["iphone 7"]),
    ("forgets everything", "forget_me",
     "Delete all my data",
     lambda m, r: not any(m.count(ANNA).values())),
]


def main():
    for model in (SMALL, LARGE):
        good, tokens, seconds = 0, 0, 0.0
        print(f"\n{model}")
        for label, route, message, check in CASES:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                m = Memory(folder)
                m.add_fact(ANNA, "Apple", "device", "iPhone 7", "2017-10-01")
                m.add_fact(ANNA, "Apple", "address", "12 Rose Street", "2017-10-01")
                m.add_summary(ANNA, "Apple", 1, "2017-10-01",
                              "Her replacement battery was sent but never arrived.")
                m.add_fact(BEN, "Amazon", "issue", "late parcel", "2017-10-02")
                r = run(m, ANNA, "Apple", message, "2017-11-01", route, model)
                ok = check(m, r) and m.count(BEN)["facts"] == 1
            good += ok
            tokens += r.tokens
            seconds += r.seconds
            print(("  PASS   " if ok else "  WRONG  ") + label)
            if not ok:
                print(f"         message: {message}")
                for t in r.trace or ["no tool called"]:
                    print(f"         {t}")
        n = len(CASES)
        print(f"  {good}/{n} correct, {tokens / n:.0f} tokens"
              f" and {seconds / n:.2f} s per message")


if __name__ == "__main__":
    main()
