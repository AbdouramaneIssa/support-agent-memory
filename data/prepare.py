"""Rebuild customer conversations from the free Kaggle Customer Support on Twitter dataset.

Run from the project folder:  python -m data.prepare

The dataset is downloaded with kagglehub into data/raw/ (gitignored) and is
never committed. The script writes:
  data/stats.json                 counts for the report
  data/selected.json              metadata for the ~100 selected customers
  data/conversations/<id>.json    their conversations, in ingest() format
  data/sample/<id>.json           10 customers for B to test the memory early
  data/sample/index.json          brand + file list for those 10 customers

Each conversation file is a list of sessions:
  [{"session_no": 1, "date": "2017-10-01",
    "turns": [{"author": "customer" | "brand", "text": "..."}]}]
"""
import argparse
import html
import json
import os
import random
import re
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import pandas as pd

DATASET = "thoughtvector/customer-support-on-twitter"
BRAND_NAMES = {
    "AmazonHelp": "Amazon",
    "AppleSupport": "Apple",
    "Uber_Support": "Uber",
    "SpotifyCares": "Spotify",
    "Delta": "Delta",
}
DATE_FORMAT = "%a %b %d %H:%M:%S %z %Y"
URL = re.compile(r"https?://\S+|www\.\S+", re.I)
MENTION = re.compile(r"(?<!\w)@[A-Za-z0-9_]{1,30}")
SPACE = re.compile(r"\s+")
JUNK = re.compile(r"^[\W_]+$")


def clean(text):
    """Keep what the customer and the brand actually wrote, without handles or URLs."""
    if not isinstance(text, str):
        return ""
    text = html.unescape(text)
    text = URL.sub(" ", text)
    text = MENTION.sub(" ", text)
    text = " ".join(text.split())
    if len(text) < 3 or JUNK.match(text):
        return ""
    return text


def load_raw(csv_path=None):
    """Return the path to twcs.csv, downloading the free dataset if needed."""
    root = Path(__file__).resolve().parent
    target = root / "raw" / "twcs.csv"
    if csv_path:
        return Path(csv_path)
    if target.exists():
        return target
    if os.environ.get("TWCS_CSV"):
        return Path(os.environ["TWCS_CSV"])
    import kagglehub

    path = kagglehub.dataset_download(DATASET)
    found = Path(path) / "twcs" / "twcs.csv"
    if not found.exists():
        found = next(Path(path).rglob("twcs.csv"), None)
    if found is None:
        raise FileNotFoundError(f"No twcs.csv in {path}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(found, target)
    return target


def read_tweets(csv_path):
    cols = ["tweet_id", "author_id", "inbound", "created_at", "text",
            "in_response_to_tweet_id"]
    return pd.read_csv(csv_path, usecols=cols, low_memory=False)


def to_sessions(rows, gap_hours):
    """Split chronological turns into sessions whenever there is a long gap."""
    rows = sorted(rows, key=lambda r: r["ts"])
    gap = pd.Timedelta(hours=gap_hours)
    sessions, current = [], []
    for row in rows:
        if current and row["ts"] - current[-1]["ts"] > gap:
            sessions.append(current)
            current = []
        current.append(row)
    if current:
        sessions.append(current)

    result = []
    for s in sessions:
        turns = [{"author": r["author"], "text": r["text"]} for r in s]
        if ({t["author"] for t in turns} == {"customer", "brand"}
                and len(turns) >= 2):
            result.append({
                "session_no": len(result) + 1,
                "date": s[0]["ts"].strftime("%Y-%m-%d"),
                "turns": turns,
            })
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", help="Path to an existing twcs.csv")
    parser.add_argument("--gap-hours", type=float, default=24,
                        help="Silence between turns that starts a new session")
    parser.add_argument("--per-brand", type=int, default=20,
                        help="Selected customers per brand (5 brands)")
    parser.add_argument("--sample", type=int, default=10,
                        help="Number of customers in the early sample")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    csv_path = load_raw(args.csv)
    print(f"Reading {csv_path}")
    df = read_tweets(csv_path)
    df["ts"] = pd.to_datetime(df["created_at"], format=DATE_FORMAT, utc=True)
    df["author_id"] = df["author_id"].astype(str)
    df["parent"] = pd.to_numeric(df["in_response_to_tweet_id"], errors="coerce")

    author_by_tweet = dict(zip(df["tweet_id"].tolist(), df["author_id"].tolist()))
    inbound = df["inbound"] == True  # noqa: E712
    outbound = ~inbound

    # A brand reply belongs to the customer whose tweet it answers.
    brand = df[outbound].copy()
    brand["customer"] = brand["parent"].map(author_by_tweet)
    brand = brand[brand["customer"].notna() & brand["customer"].str.isdigit()]
    brand["brand_handle"] = brand["author_id"]

    # Every customer tweet is assigned to the brand it replied to, or to the
    # brand whose reply answers it (a thread's first tweet has no parent).
    brand_by_tweet = dict(zip(brand["tweet_id"].tolist(),
                              brand["brand_handle"].tolist()))
    answered_by = {
        int(tid): handle
        for tid, handle in zip(brand["parent"].tolist(),
                               brand["brand_handle"].tolist())
        if pd.notna(tid)
    }
    customer = df[inbound & df["author_id"].str.isdigit()].copy()
    customer = customer[
        customer["author_id"].isin(set(brand["customer"]))
        & (customer["tweet_id"].isin(answered_by)
           | customer["parent"].map(brand_by_tweet).notna())
    ]
    customer["brand_handle"] = (
        customer["parent"].map(brand_by_tweet)
        .fillna(customer["tweet_id"].map(answered_by))
    )

    # Count all customers with 3+ sessions, across every brand in the dataset.
    all_turns = defaultdict(list)
    for row in brand.itertuples(index=False):
        text = clean(row.text)
        if text:
            all_turns[(row.customer, row.brand_handle)].append(
                (row.ts, "brand", text))
    for row in customer.itertuples(index=False):
        if not isinstance(row.brand_handle, str):
            continue
        text = clean(row.text)
        if text:
            all_turns[(row.author_id, row.brand_handle)].append(
                (row.ts, "customer", text))

    sessions_by_pair = {}
    for key, turns in all_turns.items():
        rows = [{"ts": ts, "author": author, "text": text}
                for ts, author, text in turns]
        sessions = to_sessions(rows, args.gap_hours)
        if sessions:
            sessions_by_pair[key] = sessions

    total_3plus_customers = len({
        cust for (cust, _), sessions in sessions_by_pair.items()
        if len(sessions) >= 3
    })
    brand_3plus = Counter(
        handle for (_, handle), sessions in sessions_by_pair.items()
        if len(sessions) >= 3
    )

    # Choose the five brands with the most returning customers, using the
    # pre-agreed shortlist when those brands all qualify.
    available = [h for h in BRAND_NAMES if brand_3plus[h] >= args.per_brand]
    if len(available) < 5:
        available = [h for h, _ in brand_3plus.most_common(5)]
    brands = available[:5]
    brand_names = {h: BRAND_NAMES.get(h, h) for h in brands}

    pairs = sorted(sessions_by_pair)
    random.Random(args.seed).shuffle(pairs)

    conv_dir = root / "conversations"
    sample_dir = root / "sample"
    conv_dir.mkdir(parents=True, exist_ok=True)
    sample_dir.mkdir(parents=True, exist_ok=True)
    for folder in (conv_dir, sample_dir):
        for old in folder.glob("*.json"):
            old.unlink()

    selected, sample = [], []
    per_handle = Counter()
    sample_per_handle = Counter()
    n_sample = max(0, min(args.sample, 5 * 2))

    for handle in brands:
        candidates = [p for p in pairs
                      if p[1] == handle
                      and 3 <= len(sessions_by_pair[p]) <= 8]
        for cust, h in candidates:
            if per_handle[handle] >= args.per_brand:
                break
            sessions = sessions_by_pair[(cust, h)]
            customer_id = f"{brand_names[handle].lower().replace(' ', '_')}_{cust}"
            turns = sum(len(s["turns"]) for s in sessions)
            record = {
                "customer_id": customer_id,
                "brand": brand_names[handle],
                "sessions": len(sessions),
                "turns": turns,
                "first_date": min(s["date"] for s in sessions),
                "last_date": max(s["date"] for s in sessions),
            }
            path = conv_dir / f"{customer_id}.json"
            path.write_text(json.dumps(sessions, ensure_ascii=False, indent=2),
                            encoding="utf-8")
            selected.append({**record, "file": f"data/conversations/{path.name}"})
            per_handle[handle] += 1
            if (n_sample and sample_per_handle[handle] < n_sample // 5
                    and len(sample) < n_sample):
                sample_path = sample_dir / f"{customer_id}.json"
                shutil.copyfile(path, sample_path)
                sample.append({**record, "file": f"data/sample/{sample_path.name}"})
                sample_per_handle[handle] += 1

    stats = {
        "dataset": DATASET,
        "tweets": int(len(df)),
        "distinct_brand_handles": int(df.loc[outbound, "author_id"].nunique()),
        "distinct_customer_ids": int(df.loc[inbound, "author_id"].nunique()),
        "session_gap_hours": args.gap_hours,
        "customers_with_3_or_more_sessions": total_3plus_customers,
        "returning_customers_by_brand": {brand_names.get(h, h): n
                                         for h, n in brand_3plus.most_common(10)},
        "selected_brands": list(brand_names.values()),
        "selected_customers": len(selected),
        "selected_per_brand": {brand_names[h]: per_handle[h] for h in brands},
        "sample_customers": len(sample),
        "sample_per_brand": {brand_names[h]: sample_per_handle[h] for h in brands},
    }
    (root / "stats.json").write_text(json.dumps(stats, indent=2) + "\n",
                                     encoding="utf-8")
    (root / "selected.json").write_text(json.dumps(selected, indent=2) + "\n",
                                        encoding="utf-8")
    (sample_dir / "index.json").write_text(json.dumps(sample, indent=2) + "\n",
                                           encoding="utf-8")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
