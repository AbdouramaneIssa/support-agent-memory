"""One place to call the local models, and to measure what each call costs."""
import json
import os
from dataclasses import dataclass

import ollama

SMALL = "qwen2.5:3b"
LARGE = "qwen2.5:7b"
CONTEXT = 16384  # same on every computer; a longer prompt would be cut

# OLLAMA_HOST=0.0.0.0 tells the server to listen everywhere, but Windows cannot
# connect to that address, so we call the local machine instead.
_host = os.environ.get("OLLAMA_HOST", "").replace("0.0.0.0", "127.0.0.1")
_client = ollama.Client(host=_host or None)


@dataclass
class Answer:
    data: dict       # the model's answer, already parsed from JSON
    tokens: int      # tokens read + tokens written
    seconds: float


def ask_json(model, system, user, schema):
    """Ask a model for an answer that must follow a JSON schema.
    Temperature 0 and a fixed seed make runs as repeatable as possible."""
    first = _ask_json(model, system, user, schema, 300)
    try:
        return _parse(first)
    except json.JSONDecodeError:
        # The answer was cut before its end: try once more with more room.
        second = _parse(_ask_json(model, system, user, schema, 1200))
        cost = _cost(first)
        return Answer(second.data, second.tokens + cost[0], second.seconds + cost[1])


def _ask_json(model, system, user, schema, length):
    return _client.chat(
        model=model,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": user}],
        format=schema,
        options={"temperature": 0, "seed": 2026, "num_predict": length,
                 "num_ctx": CONTEXT},
    )


def _parse(r):
    return Answer(json.loads(r["message"]["content"]), *_cost(r))


def _cost(r):
    """Tokens and seconds. Loading the model happens once, so it is not counted."""
    tokens = (r.get("prompt_eval_count") or 0) + (r.get("eval_count") or 0)
    seconds = ((r.get("total_duration") or 0) - (r.get("load_duration") or 0)) / 1e9
    return tokens, seconds


def ask_tools(model, messages, tools):
    """Let a model choose tools. Returns (message, tokens, seconds)."""
    r = _client.chat(model=model, messages=messages, tools=tools,
                     options={"temperature": 0, "seed": 2026, "num_predict": 300,
                 "num_ctx": CONTEXT})
    return r["message"], *_cost(r)
