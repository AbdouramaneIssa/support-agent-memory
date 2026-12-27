# support-agent-memory
Customer support agent with long-term memory that forgets on request


## What it does

A support agent that remembers returning customers, updates facts that change, says "I don't know" when it has no information, and forgets a customer on request.

## Structure

| Folder | Content | Owner |
| --- | --- | --- |
| `data/` | Data preparation scripts and a 10-customer sample | A |
| `evaluation/` | 100 questions, deletion and poisoning tests, results | A |
| `frontend/` | React page (created with Vite) | A |
| `backend/memory/` | SQLite and Chroma memory | B |
| `backend/agents/` | Router, Memory, Support and Checker agents | B |
| `backend/baselines/` | No memory, and full history in the prompt | B |
| `backend/api/` | FastAPI routes | B |
| `docs/` | API contract, slides | Both |

A: Monisha. B: Abdouramane.

## Rules

- Work on your own branch, then open a pull request to `main`.
- Never commit the full dataset, `.env` files or generated databases.
- Agents must never read the expected answers in `evaluation/`.

## Data

Customer Support on Twitter (Kaggle, non-commercial licence). Download it into `data/raw/`, which Git ignores.
