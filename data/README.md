# Data preparation (Monisha)

Source: **Customer Support on Twitter**, Kaggle dataset
`thoughtvector/customer-support-on-twitter` (free, non-commercial licence).
Downloaded with `kagglehub` into `data/raw/twcs.csv`, which Git ignores. The
full dataset is never committed.

```bash
python -m data.prepare     # ~1 minute on twcs.csv; fetches it if missing
```

## How conversations are rebuilt

1. Parse tweet timestamps (`%a %b %d %H:%M:%S %z %Y`) and resolve each brand
   reply to the customer whose tweet it answers via `in_response_to_tweet_id`
   (about 99.6% direct matches; the rest are dropped).
2. Assign every customer tweet either to the brand it replied to, or to the
   brand whose reply answers it. This keeps the opening tweet of a thread whose
   `in_response_to_tweet_id` is empty (244 of 348 sessions previously started
   with the brand; after the fix, only 2 of 336 selected sessions do).
3. Clean text: unescape HTML, remove handles and URLs, collapse whitespace,
   drop empty or punctuation-only turns.
4. Sort each `(customer, brand)` pair by time and split into sessions whenever
   the gap between turns exceeds 24 hours. Keep sessions with both a customer
   and a brand turn.
5. Count customers with 3 or more sessions, then select 5 brands × 20
   returning customers with 3–8 sessions (seed 2026).

## Numbers (`data/stats.json`)

| Measure | Value |
| --- | --- |
| Tweets read | 2,811,774 |
| Distinct customer IDs | 702,669 |
| Customers with ≥3 sessions (all brands) | 14,335 |
| Selected brands | Amazon, Apple, Uber, Spotify, Delta |
| Selected customers | 100 (20 per brand) |
| Early sample for B | 10 (2 per brand) |

## Committed files

- `data/stats.json`, `data/selected.json` — counts and metadata only
- `data/conversations/<customer_id>.json` — the 100 selected customers
- `data/sample/<customer_id>.json`, `data/sample/index.json` — the 10-customer
  sample promised to B by 28 December

Each conversation file matches the format expected by
`backend/agents/ingest.py:ingest()`:

```json
[{"session_no": 1, "date": "2017-10-01",
  "turns": [{"author": "customer", "text": "..."},
            {"author": "brand", "text": "..."}]}]
```
