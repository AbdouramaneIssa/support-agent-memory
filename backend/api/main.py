"""API between the React page and the agents. For a local demo only: no login.

Start it from the project folder:  python -m uvicorn backend.api.main:app --port 8000
Try it in the browser:             http://127.0.0.1:8000/docs
"""
import os
from datetime import datetime
from functools import lru_cache
from typing import Literal

import ollama
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.agents.llm import LARGE, SMALL
from backend.agents.orchestrator import handle
from backend.memory.store import Memory

app = FastAPI(title="Support agent with memory")
app.add_middleware(  # lets the React page (Vite, port 5173) call this API
    CORSMiddleware, allow_methods=["*"], allow_headers=["*"],
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"])


@lru_cache
def get_memory():
    return Memory(os.environ.get("MEMORY_FOLDER", "memory_data"))


class ChatRequest(BaseModel):
    customer_id: str = Field(min_length=1)
    brand: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=2000)
    model: Literal["small", "large"] = "large"
    defence: bool = True  # False shows the poisoning attack without protection


@app.get("/customers")
def customers(memory: Memory = Depends(get_memory)):
    return memory.get_customers()


@app.post("/chat")
def chat(q: ChatRequest, memory: Memory = Depends(get_memory)):
    try:
        r = handle(memory, q.customer_id, q.brand, q.message,
                   datetime.now().isoformat(timespec="seconds"),
                   SMALL if q.model == "small" else LARGE, defence=q.defence)
    except (ConnectionError, ollama.ResponseError) as e:
        raise HTTPException(503, f"Ollama does not answer: {e}") from e
    return {"reply": r.reply, "route": r.route, "knows": r.knows,
            "handoff": r.handoff,
            "memories": {"facts": r.facts, "summaries": r.summaries},
            "trace": r.trace, "tokens": r.tokens, "seconds": round(r.seconds, 2)}


@app.get("/memory/{customer_id}")
def read_memory(customer_id: str, memory: Memory = Depends(get_memory)):
    return {"facts": memory.get_facts(customer_id, include_superseded=True),
            "summaries": memory.get_summaries(customer_id),
            "count": memory.count(customer_id)}


@app.delete("/memory/{customer_id}")
def forget(customer_id: str, memory: Memory = Depends(get_memory)):
    return memory.delete_customer(customer_id)
