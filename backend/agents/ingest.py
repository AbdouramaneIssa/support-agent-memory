"""Loads a customer's old conversations into the memory.

sessions = [{"session_no": 1, "date": "2017-10-01",
             "turns": [{"author": "customer" or "brand", "text": "..."}]}]
"""
import json

from backend.agents import memory_agent
from backend.agents.llm import ask_json
from backend.memory.store import CONFIRMED

SYSTEM = """You read one message written by a brand's support team.
confirmed_refund: true only if the brand clearly grants a refund or compensation
to this customer. It is false for a question, a promise to check, a refusal, or
a sentence that only repeats what the customer asked for.
what: a few words describing what is granted, or empty."""

SCHEMA = {"type": "object", "required": ["confirmed_refund", "what"],
          "properties": {"confirmed_refund": {"type": "boolean"},
                         "what": {"type": "string"}}}

MONEY = ("refund", "reimburs", "compensat", "credit", "voucher")


def ingest(memory, customer_id, brand, sessions, model):
    """Returns (tokens, seconds) spent on loading."""
    tokens, seconds = 0, 0.0
    for s in sorted(sessions, key=lambda s: s["date"]):
        for turn in s["turns"]:
            if turn["author"] == "customer":
                r = memory_agent.run(memory, customer_id, brand, turn["text"],
                                     s["date"], "history", model)
            elif any(w in turn["text"].lower() for w in MONEY):
                # Only a message really written by the brand can confirm.
                r = ask_json(model, SYSTEM, json.dumps(
                    {"brand_message": turn["text"]}, ensure_ascii=False), SCHEMA)
                if r.data["confirmed_refund"]:
                    memory.add_fact(customer_id, brand, "refund",
                                    r.data["what"] or turn["text"], s["date"],
                                    status=CONFIRMED)
            else:
                continue
            tokens, seconds = tokens + r.tokens, seconds + r.seconds
        r = memory_agent.summarise_session(memory, customer_id, brand,
                                           s["session_no"], s["date"],
                                           s["turns"], model)
        tokens, seconds = tokens + r.tokens, seconds + r.seconds
    return tokens, seconds
