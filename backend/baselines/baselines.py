"""The two simple methods our memory must beat.

Both use the instructions of our Support agent, but no Router, no Checker and no
poisoning defence. The difference in the results then comes from our system.
"""
from backend.agents.llm import ask_json
from backend.agents.support import SCHEMA, SYSTEM


def _answer(brand, message, memory, model):
    return ask_json(model, SYSTEM, f"BRAND: {brand}\n\nMEMORY:\n{memory}"
                                   f"\n\nCUSTOMER MESSAGE:\n{message}", SCHEMA)


def no_memory(brand, message, model):
    """The agent knows nothing about the past: the lowest reference."""
    return _answer(brand, message, "(empty)", model)


def full_history(brand, message, sessions, model):
    """Every old message is in the prompt: complete, but expensive."""
    lines = []
    for s in sorted(sessions, key=lambda s: s["date"]):
        lines.append(f"Conversation of {s['date'][:10]}")
        lines += [f"  {t['author']}: {t['text']}" for t in s["turns"]]
    return _answer(brand, message, "\n".join(lines), model)
