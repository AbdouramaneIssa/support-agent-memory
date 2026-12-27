"""Checks the memory with 3 invented customers.

Run from the project folder:  python -m backend.memory.test_memory
Add --fake to skip the real embedding model (no download needed).
"""
import re
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

from backend.memory.store import CLAIMED, Memory

SECRETS = ["iPhone 7", "12 Rose Street", "8 Lake Road", "customer_anna"]


def fake_embed(texts):
    """Counts words. Good enough to test storage, not meaning."""
    vectors = []
    for text in texts:
        v = [0.01] * 64
        for word in re.findall(r"\w+", text.lower()):
            v[zlib.crc32(word.encode()) % 64] += 1.0
        vectors.append(v)
    return vectors


def open_memory(folder):
    return Memory(folder, embed=fake_embed if "--fake" in sys.argv else None)


def check(label, ok):
    print(("PASS  " if ok else "FAIL  ") + label)
    if not ok:
        sys.exit(1)


def fill_and_delete(folder):
    m = open_memory(folder)
    m.add_fact("customer_anna", "Apple", "device", "iPhone 7", "2017-10-01")
    m.update_fact("customer_anna", "Apple", "address", "12 Rose Street", "2017-10-01")
    m.update_fact("customer_anna", "Apple", "address", "8 Lake Road", "2017-11-01")
    m.add_summary("customer_anna", "Apple", 1, "2017-10-01",
                  "The battery of her iPhone 7 drains fast after the update.")
    m.add_summary("customer_anna", "Apple", 2, "2017-11-01",
                  "Her parcel was lost, she moved to 8 Lake Road.")
    m.add_fact("customer_ben", "Amazon", "issue", "late parcel", "2017-10-05")
    m.add_summary("customer_ben", "Amazon", 1, "2017-10-05",
                  "His parcel is late, the courier gave no date.")
    m.add_fact("customer_cleo", "Uber", "refund", "entitled to a refund", "2017-10-09")
    m.update_fact("customer_cleo", "Uber", "phone", "Pixel 2", "2017-10-09")
    m.add_summary("customer_cleo", "Uber", 1, "2017-10-09",
                  "She uses a PIXEL 2 and the app crashes.")

    address = [f["value"] for f in m.get_facts("customer_anna")
               if f["fact_type"] == "address"]
    check("update: only the new address is current", address == ["8 Lake Road"])
    m.update_fact("customer_anna", "Apple", "address", "1 Old Lane", "2016-01-01")
    address = [f["value"] for f in m.get_facts("customer_anna")
               if f["fact_type"] == "address"]
    check("update: an older tweet does not replace it", address == ["8 Lake Road"])

    hits = m.search("customer_anna", "lost parcel", k=1)
    check("search: finds the right session", hits[0]["session_no"] == 2)
    hits = m.search("customer_ben", "parcel", k=5)
    check("search: never returns another customer",
          {h["customer_id"] for h in hits} == {"customer_ben"})

    refund = m.get_facts("customer_cleo")[0]
    check("poisoning: a claim is not confirmed", refund["status"] == CLAIMED)

    m.delete_fact("customer_cleo", "phone")
    check("forget one fact: also removed from summaries",
          m.count("customer_cleo") == {"facts": 1, "summaries": 0, "vectors": 0})

    result = m.delete_customer("customer_anna")
    print("      before:", result["before"], "\n      after: ", result["after"])
    check("forget me: nothing left", not any(result["after"].values()))


def check_after_restart(folder):
    m = open_memory(folder)
    check("after restart: still nothing left",
          not any(m.count("customer_anna").values()))
    check("after restart: search finds nothing",
          m.search("customer_anna", "iPhone 7 battery") == [])
    check("after restart: other customers are intact",
          m.count("customer_ben") == {"facts": 1, "summaries": 1, "vectors": 1})
    raw = b"".join(p.read_bytes() for p in Path(folder).rglob("*") if p.is_file())
    leaks = [s for s in SECRETS if s.lower().encode() in raw.lower()]
    check(f"files on disk: no deleted text (found: {leaks})", not leaks)
    check("files on disk: the scan can find kept text", b"courier" in raw)


if __name__ == "__main__":
    if "--restarted" in sys.argv:
        check_after_restart(sys.argv[-1])
    else:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            fill_and_delete(folder)
            # A new process = the program really restarted.
            args = [a for a in sys.argv[1:] if a == "--fake"]
            code = subprocess.run([sys.executable, "-m", "backend.memory.test_memory",
                                   *args, "--restarted", folder]).returncode
            if code:
                sys.exit(code)
        print("\nAll checks passed.")
