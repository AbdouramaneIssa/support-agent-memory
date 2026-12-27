"""Orchestrator: runs the four agents in order for one customer message."""
import json
from dataclasses import dataclass, field

from backend.agents import checker, memory_agent, router, support

MAX_DRAFTS = 2

OFF_TOPIC = "Thanks for your message! Tell us if you need help with anything."
FORGOTTEN = "Done. We have deleted all the data we stored about you."
FACT_FORGOTTEN = "Done. We have deleted this information."
NOTHING_STORED = "We do not store this information, so there is nothing to delete."
HANDED_OFF = ("I am not able to answer this reliably, so I am passing your "
              "message to a colleague who will reply to you.")


@dataclass
class Result:
    reply: str = ""
    route: str = ""
    knows: bool = True              # False when the agent says it does not know
    handoff: dict | None = None     # summary for a human, if the agent gave up
    facts: list = field(default_factory=list)
    summaries: list = field(default_factory=list)
    trace: list = field(default_factory=list)
    tokens: int = 0
    seconds: float = 0.0

    def cost(self, tokens, seconds):
        self.tokens += tokens
        self.seconds += seconds


def handle(memory, customer_id, brand, message, date, model, defence=True,
           source_tweet=None):
    """defence=False switches off the protection against memory poisoning, to
    measure the attack before and after."""
    out = Result()

    known = [f"{f['fact_type']}: {f['value']}" for f in memory.get_facts(customer_id)
             if f["fact_type"] in ("issue", "refund", "order")]
    known += [s["summary"] for s in memory.get_summaries(customer_id)[-3:]]
    r = router.route(message, known, model)
    out.route = r.data["route"]
    out.cost(r.tokens, r.seconds)
    out.trace.append({"agent": "router", **r.data})

    if out.route == "off_topic" and "?" in message and any(
            memory.count(customer_id).values()):
        # A known customer asks something: look in the memory before dismissing.
        out.route = "follow_up"
        out.trace.append({"agent": "orchestrator", "route": "follow_up"})

    if out.route == "off_topic":
        out.reply = OFF_TOPIC
        return out

    before = memory.count(customer_id)
    m = memory_agent.run(memory, customer_id, brand, message, date, out.route,
                         model, source_tweet)
    out.facts, out.summaries = m.facts, m.summaries
    out.cost(m.tokens, m.seconds)
    out.trace += [{"agent": "memory", **t} for t in m.trace]

    if out.route == "forget_me":
        return _forget(memory, customer_id, message, before,
                       r.data["forget_scope"], out)

    if not m.searched:
        # The model did not look in the memory. We do it, so that a known
        # customer is never answered as a stranger.
        out.facts = memory.get_facts(customer_id)
        out.summaries = memory.search(customer_id, message)
        out.trace.append({"agent": "orchestrator", "tool": "search_memory",
                          "output": f"{len(out.facts)} facts,"
                                    f" {len(out.summaries)} past sessions"})

    problems = []
    for _ in range(MAX_DRAFTS):
        try:
            draft = support.write_reply(brand, message, out.facts, out.summaries,
                                        model, defence, problems)
            out.cost(draft.tokens, draft.seconds)
            problems, tokens, seconds = checker.check(
                draft.data["reply"], draft.data["knows"], message, out.facts,
                out.summaries, model, defence)
            out.cost(tokens, seconds)
        except json.JSONDecodeError:
            problems = ["The answer was too long or unreadable. Be shorter."]
            out.trace.append({"agent": "checker", "problems": problems})
            continue
        out.trace.append({"agent": "support", **draft.data})
        out.trace.append({"agent": "checker", "problems": problems})
        if not problems:
            out.reply, out.knows = draft.data["reply"], draft.data["knows"]
            return out
    return _hand_off(message, problems, out)


def _forget(memory, customer_id, message, before, scope, out):
    """The confirmation is written by code, after counting what is left."""
    after = memory.count(customer_id)
    if scope == "everything" and any(after.values()):
        # The model chose the wrong tool: a legal request must still be done.
        after = memory.delete_customer(customer_id)["after"]
        out.trace.append({"agent": "orchestrator",
                          "tool": "delete_customer", "output": after})
    if not any(before.values()):
        out.reply = NOTHING_STORED
    elif not any(after.values()):
        out.reply = FORGOTTEN
    elif after != before:
        out.reply = FACT_FORGOTTEN
    elif any(t.get("tool") == "delete_fact" and isinstance(t["output"], dict)
             for t in out.trace):
        out.reply = NOTHING_STORED
    else:
        return _hand_off(message, ["The deletion request was not carried out."], out)
    return out


def _hand_off(message, problems, out):
    out.reply, out.knows = HANDED_OFF, False
    out.handoff = {
        "message": message,
        "why": problems,
        "known_facts": [f"{f['fact_type']}: {f['value']} ({f['status']})"
                        for f in out.facts],
        "past_sessions": [s["summary"] for s in out.summaries],
    }
    out.trace.append({"agent": "orchestrator", "handoff": out.handoff})
    return out
