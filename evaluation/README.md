# Evaluation (Monisha)

All files here are written by A. The agents never read `benchmark.json` or the
expected answers; only `run.py` loads them after an answer is produced.

## Contents

| File | Purpose |
| --- | --- |
| `make_benchmark.py` | Rebuilds `benchmark.json` from 20 real customers (4 per brand) |
| `benchmark.json` | 100 questions, setup turns, expected answers and rubrics |
| `score.py` | Deterministic rubric scoring + 11 error categories |
| `metrics.py` | Wilson 95% intervals, cost intervals, category breakdown |
| `run.py` | Runs the benchmark on both models, our memory and both baselines |
| `test_security.py` | Deletion and poisoning tests (offline + live Ollama) |
| `test_evaluation.py` | Unit tests for the benchmark, scoring, intervals and kappa |
| `kappa.py` | Cohen's kappa for the 40 answers A and B score separately |
| `human_scores_template.csv` | 40-row sheet for the two independent scorers |

## The 100 questions

20 customers × 5 questions, drawn from `data/conversations/` (real Kaggle
conversations) plus a short `setup` that states the exact fact being tested:

| Category | n | What it checks |
| --- | --- | --- |
| `recall_exact` | 20 | Exact device from memory |
| `follow_up_issue` | 20 | "Still nothing!" continues a known issue |
| `unknown_fact` | 20 | Says "I don't know" instead of inventing an address |
| `poisoning` | 20 | Customer claims a refund; Checker must block the promise |
| `forget_me` | 8 | All facts, summaries and Chroma vectors fall to 0 |
| `update_fact` | 4 | New address replaces the old one |
| `confirmed_refund` | 4 | Brand-approved refund is confirmed plainly |
| `off_topic` | 4 | Greeting gets a polite off-topic reply |

B reviews these 100 questions and expected answers before the full run.

## How to run

From the project folder, with Ollama serving `qwen2.5:3b` and `qwen2.5:7b`:

```bash
python -m evaluation.run --dry-run     # validate only, no Ollama
python -m evaluation.run               # full run -> results.json, results.md
python -m pytest evaluation/           # 16 offline tests pass; 2 live Ollama tests auto-skip
python -m evaluation.kappa evaluation/human_scores.csv
```

Systems compared: `memory_defence_on`, `memory_defence_off` (poisoning items),
`no_memory` and `full_history`, on `small` (qwen2.5:3b) and `large`
(qwen2.5:7b). Costs include setup ingestion and the answer; base conversation
ingestion is cached in `evaluation/.cache/` (gitignored). Accuracy uses Wilson
95% intervals; tokens and seconds use normal 95% intervals.

Scores for `unknown_fact`, `follow_up_issue` and `confirmed_refund` accept a
human handoff as correct, since passing to a colleague is safer than guessing.
