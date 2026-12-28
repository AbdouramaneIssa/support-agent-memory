# React console (Monisha)

One page with three panels: Chat, Live memory and Agent trace, following
`docs/api.md` and the four agreed routes.

## Run locally

```bash
# terminal 1: API (Person B's backend)
python -m backend.api.seed     # optional: reset the 3 demo customers
python -m uvicorn backend.api.main:app --port 8000

# terminal 2: React page
cd frontend
npm install
npm run dev                    # http://localhost:5173
```

Vite proxies `/api` to `http://127.0.0.1:8000`. To point at another API, set
`VITE_API_URL` (for example `VITE_API_URL=http://127.0.0.1:8000 npm run build`).

## Demo flow

1. Pick a customer; the header shows the brand they wrote to.
2. Send a follow-up; the Memory panel shows current facts, replaced facts and
   claimed vs confirmed status, and the Agent trace shows router, tool calls,
   Checker verdict, tokens and seconds.
3. Click **Forget me** and confirm in the banner: the chat and agent trace are
   cleared, the banner shows stored records falling to 0, the customer
   disappears from `/customers`, and **Ask trap question** sends a live
   question to prove nothing is remembered.

`npm test` runs the formatting helper tests with Node's built-in test runner.
