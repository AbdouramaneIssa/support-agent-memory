"""Measures the raw speed of the large model, to explain slow results.

Run from the project folder:  python -m backend.agents.speed
"""
import subprocess
import threading
import time

from backend.agents.llm import CONTEXT, LARGE, _client

GPU = ["nvidia-smi", "--format=csv,noheader", "--query-gpu=pstate,clocks.sm,"
       "clocks.max.sm,power.draw,temperature.gpu,utilization.gpu,memory.used,memory.total"]


def gpu():
    try:
        return subprocess.run(GPU, capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return "nvidia-smi not available"


def measure(label, options):
    seen = []

    def look():
        time.sleep(1.5)  # while the model is writing
        seen.append(gpu())

    ask = dict(model=LARGE, options={"temperature": 0, "seed": 1, "num_predict": 250,
                                     **options},
               messages=[{"role": "user", "content": "Write a long story about rain."}])
    _client.chat(**ask)  # first call: loads the model, not measured
    watcher = threading.Thread(target=look)
    watcher.start()
    start = time.perf_counter()
    r = _client.chat(**ask)
    clock = time.perf_counter() - start
    watcher.join()
    s = lambda name: (r.get(name) or 0) / 1e9
    print(f"\n{label}")
    print(f"  {(r.get('eval_count') or 0) / (s('eval_duration') or 1):.0f} tokens written per second")
    print(f"  total {s('total_duration'):.2f} s = load {s('load_duration'):.2f}"
          f" + read {s('prompt_eval_duration'):.2f} + write {s('eval_duration'):.2f}"
          f" + other (measured outside: {clock:.2f} s)")
    print(f"  GPU while writing: {seen[0]}")


if __name__ == "__main__":
    print("GPU at rest:", gpu())
    measure("Ollama's own context size", {})
    measure(f"Our context size ({CONTEXT})", {"num_ctx": CONTEXT})
