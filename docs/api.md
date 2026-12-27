# API contract

Address: `http://127.0.0.1:8000`. Interactive page: `http://127.0.0.1:8000/docs`.

## `GET /customers`

```json
[{"customer_id": "demo_anna", "brand": "Apple"}]
```

A customer disappears from this list after "Forget me".

## `POST /chat`

Send:

```json
{"customer_id": "demo_anna", "brand": "Apple", "message": "Still nothing!", "model": "large", "defence": true}
```

`model` is `"small"` or `"large"` (default). `defence: false` turns off the protection against memory poisoning.

Receive:

| Field | Meaning |
| --- | --- |
| `reply` | Text to show in the chat |
| `route` | `new_issue`, `follow_up`, `forget_me` or `off_topic` |
| `knows` | `false` when the agent says it does not have the information |
| `handoff` | `null`, or the summary for a human when the agent gives up |
| `memories` | `{"facts": [...], "summaries": [...]}` used for this reply |
| `trace` | List of steps. Each one has an `agent`, then its own fields |
| `tokens`, `seconds` | Cost of this message |

Expect a few seconds of waiting. Status 422 means a wrong request, 503 means Ollama is not running.

## `GET /memory/{customer_id}`

```json
{"facts": [], "summaries": [], "count": {"facts": 0, "summaries": 0, "vectors": 0}}
```

A fact has `fact_type`, `value`, `valid_from`, `status` (`claimed_by_customer` or `confirmed_by_brand`) and `superseded` (`1` = replaced by a newer fact). A summary has `session_no`, `session_date` and `summary`.

## `DELETE /memory/{customer_id}`

Used by the "Forget me" button.

```json
{"before": {"facts": 3, "summaries": 1, "vectors": 1}, "after": {"facts": 0, "summaries": 0, "vectors": 0}}
```

# Data format for old conversations

`ingest()` in `backend/agents/ingest.py` loads one customer. It expects:

```json
[{"session_no": 1, "date": "2017-10-01", "turns": [{"author": "customer", "text": "..."}, {"author": "brand", "text": "..."}]}]
```
