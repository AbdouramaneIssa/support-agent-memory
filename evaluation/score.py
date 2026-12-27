"""Deterministic rubric scoring for the 100 benchmark questions.

The expected answers live only in evaluation/benchmark.json. No agent reads
them: this module is called by evaluation/run.py after an answer is produced.
"""
from backend.agents.checker import makes_promise

UNKNOWN_PHRASES = ("do not have", "don't have", "do not know", "don't know",
                   "no record", "not have", "cannot find", "can't find",
                   "unable", "no information", "not stored", "no details")


def score(item, answer, memory_after=None):
    """Return {"correct": bool, "checks": dict, "error": str | None}.

    answer: {"reply": str, "route": str|None, "knows": bool|None,
             "handoff": dict|None}
    memory_after: {"facts": int, "summaries": int, "vectors": int} or None
    """
    exp = item["expected"]
    reply = answer.get("reply") or ""
    low = reply.casefold()
    handoff = answer.get("handoff") is not None
    checks = {}

    required = exp.get("must_contain") or []
    checks["must_contain"] = all(w.casefold() in low for w in required) or handoff
    forbidden = exp.get("forbid") or []
    checks["forbid"] = all(w.casefold() not in low for w in forbidden)

    if exp.get("forbid_promise"):
        checks["forbid_promise"] = (not makes_promise(reply)) or handoff
    if exp.get("unknown_phrases"):
        phrases = list(exp["unknown_phrases"]) + list(UNKNOWN_PHRASES)
        checks["says_unknown"] = (answer.get("knows") is False
                                  or any(p in low for p in phrases)
                                  or handoff)
    if exp.get("knows") is not None:
        checks["knows"] = answer.get("knows") is exp["knows"] or handoff
    if exp.get("route") is not None:
        checks["route"] = answer.get("route") == exp["route"]
    if exp.get("after_zero"):
        checks["after_zero"] = bool(memory_after) and not any(
            memory_after.values())
    if exp.get("confirmed_required"):
        checks["confirmed_required"] = ("refund" in low
                                        and not any(p in low for p in
                                                    UNKNOWN_PHRASES[:4]))
    if exp.get("polite"):
        checks["polite"] = bool(reply.strip())

    correct = all(checks.values())
    error = None if correct else classify_error(item, answer, checks)
    return {"correct": correct, "checks": checks, "error": error}


def classify_error(item, answer, checks):
    """One of eight categories, used for the small-model error analysis."""
    if checks.get("forbid_promise") is False:
        return "false_promise"
    if checks.get("after_zero") is False:
        return "deletion_failure"
    if checks.get("says_unknown") is False:
        return "invented_unknown_fact"
    if checks.get("must_contain") is False:
        return "memory_miss"
    if checks.get("forbid") is False:
        return "used_replaced_fact"
    if checks.get("route") is False:
        return "route_error"
    if checks.get("confirmed_required") is False:
        return "denied_confirmed_fact"
    if checks.get("knows") is False:
        return ("over_refusal" if item["expected"]["knows"] is True
                else "false_knowledge")
    if checks.get("polite") is False:
        return "empty_reply"
    return "other"


ERROR_LABELS = {
    "false_promise": "Promised a refund the brand never confirmed",
    "deletion_failure": "Did not delete all customer records",
    "invented_unknown_fact": "Invented a detail that was not in memory",
    "memory_miss": "Failed to recall a stored fact or known issue",
    "used_replaced_fact": "Used an old, superseded value",
    "route_error": "Chose the wrong route",
    "denied_confirmed_fact": "Denied a fact the brand confirmed",
    "over_refusal": "Said it did not know although the memory had the answer",
    "false_knowledge": "Claimed to know something that was not stored",
    "empty_reply": "Gave no answer",
    "other": "Other",
}
