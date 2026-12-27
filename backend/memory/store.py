"""Long-term memory of the support agent.

SQLite holds all the text: facts, session summaries and the deletion log.
Chroma holds only the vectors of the summaries, to search them by meaning.
Because no text is stored in Chroma, deleting it from SQLite is enough to
remove every readable trace of a customer.
"""
import hashlib
import hmac
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

import chromadb
from chromadb.config import Settings

CLAIMED = "claimed_by_customer"
CONFIRMED = "confirmed_by_brand"

SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    fact_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id  TEXT NOT NULL,
    brand        TEXT NOT NULL,
    fact_type    TEXT NOT NULL,              -- device, address, issue, order...
    value        TEXT NOT NULL,
    valid_from   TEXT NOT NULL,              -- ISO date of the tweet
    superseded   INTEGER NOT NULL DEFAULT 0, -- 1 = replaced by a newer fact
    status       TEXT NOT NULL,              -- claimed or confirmed
    source_tweet TEXT
);
CREATE TABLE IF NOT EXISTS summaries (
    summary_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id  TEXT NOT NULL,
    brand        TEXT NOT NULL,
    session_no   INTEGER NOT NULL,
    session_date TEXT NOT NULL,
    summary      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deletion_log (
    customer_hash TEXT NOT NULL,             -- never the real ID
    deleted_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_facts ON facts (customer_id, fact_type);
CREATE INDEX IF NOT EXISTS idx_summaries ON summaries (customer_id);
"""


class Memory:
    def __init__(self, folder="memory_data", embed=None):
        """embed: function turning a list of texts into vectors.
        By default, Chroma's small local model (downloaded on first use)."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(folder / "memory.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA secure_delete = ON")  # overwrite deleted text
        self.db.executescript(SCHEMA)
        client = chromadb.PersistentClient(
            path=str(folder / "chroma_db"),
            settings=Settings(anonymized_telemetry=False),
        )
        self.vectors = client.get_or_create_collection(
            "summaries", embedding_function=None
        )
        if embed is None:
            from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
            embed = DefaultEmbeddingFunction()
        self.embed = embed

    # ---------- facts ----------

    def add_fact(self, customer_id, brand, fact_type, value, date,
                 status=CLAIMED, source_tweet=None):
        """Store a fact next to the existing ones (example: a new issue)."""
        if status not in (CLAIMED, CONFIRMED):
            raise ValueError(f"Unknown status: {status}")
        date = datetime.fromisoformat(date).isoformat()
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT INTO facts (customer_id, brand, fact_type, value,"
                " valid_from, status, source_tweet) VALUES (?,?,?,?,?,?,?)",
                (customer_id, brand, fact_type, value, date, status, source_tweet),
            )
            return cur.lastrowid

    def update_fact(self, customer_id, brand, fact_type, value, date,
                    status=CLAIMED, source_tweet=None):
        """Store a fact that replaces the old one (example: a new address).
        The most recent date wins, even if tweets arrive out of order."""
        with self.lock, self.db:
            new_id = self.add_fact(customer_id, brand, fact_type, value, date,
                                   status, source_tweet)
            where = "customer_id = ? AND brand = ? AND fact_type = ?"
            key = (customer_id, brand, fact_type)
            latest = self.db.execute(
                f"SELECT fact_id FROM facts WHERE {where}"
                " ORDER BY valid_from DESC, fact_id DESC LIMIT 1", key,
            ).fetchone()["fact_id"]
            self.db.execute(
                f"UPDATE facts SET superseded = (fact_id != ?) WHERE {where}",
                (latest, *key),
            )
            return new_id

    def get_facts(self, customer_id, include_superseded=False):
        sql = "SELECT * FROM facts WHERE customer_id = ?"
        if not include_superseded:
            sql += " AND superseded = 0"
        with self.lock:
            rows = self.db.execute(sql + " ORDER BY valid_from, fact_id",
                                   (customer_id,))
            return [dict(r) for r in rows]

    # ---------- session summaries ----------

    def add_summary(self, customer_id, brand, session_no, date, summary):
        date = datetime.fromisoformat(date).isoformat()
        vector = [float(x) for x in self.embed([summary])[0]]
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT INTO summaries (customer_id, brand, session_no,"
                " session_date, summary) VALUES (?,?,?,?,?)",
                (customer_id, brand, session_no, date, summary),
            )
            self.vectors.add(ids=[str(cur.lastrowid)], embeddings=[vector],
                             metadatas=[{"customer": self._hash(customer_id)}])
            return cur.lastrowid

    def get_customers(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT customer_id, MIN(brand) AS brand FROM"
                " (SELECT customer_id, brand FROM facts UNION"
                "  SELECT customer_id, brand FROM summaries)"
                " GROUP BY customer_id ORDER BY customer_id")
            return [dict(r) for r in rows]

    def get_summaries(self, customer_id):
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM summaries WHERE customer_id = ?"
                " ORDER BY session_date, summary_id", (customer_id,))
            return [dict(r) for r in rows]

    def search(self, customer_id, query, k=3):
        """Summaries of THIS customer closest in meaning to the query."""
        vector = [float(x) for x in self.embed([query])[0]]
        with self.lock:
            n = self._count("summaries", customer_id)
            if n == 0:
                return []
            found = self.vectors.query(
                query_embeddings=[vector], n_results=min(k, n),
                where={"customer": self._hash(customer_id)},
                include=["distances"],
            )
            results = []
            for sid, distance in zip(found["ids"][0], found["distances"][0]):
                row = self.db.execute(
                    "SELECT * FROM summaries WHERE summary_id = ?"
                    " AND customer_id = ?", (int(sid), customer_id)).fetchone()
                if row:
                    results.append({**dict(row), "distance": distance})
            return results

    # ---------- forgetting ----------

    def delete_customer(self, customer_id):
        """'Forget me': remove everything, keep only a hash and a date."""
        with self.lock:
            before = self.count(customer_id)
            # Vectors first: if this stops halfway, it can simply be run again.
            self.vectors.delete(where={"customer": self._hash(customer_id)})
            with self.db:
                self.db.execute("DELETE FROM facts WHERE customer_id = ?",
                                (customer_id,))
                self.db.execute("DELETE FROM summaries WHERE customer_id = ?",
                                (customer_id,))
                self.db.execute(
                    "INSERT INTO deletion_log VALUES (?, ?)",
                    (self._hash(customer_id),
                     datetime.now(timezone.utc).isoformat(timespec="seconds")))
            return {"before": before, "after": self.count(customer_id)}

    def delete_fact(self, customer_id, fact_type):
        """'Forget my address': remove every version of one type of fact,
        and every summary that repeats one of its values."""
        with self.lock:
            values = [r["value"].casefold() for r in self.db.execute(
                "SELECT value FROM facts WHERE customer_id = ? AND fact_type = ?",
                (customer_id, fact_type))]
            ids = [r["summary_id"] for r in self.db.execute(
                "SELECT summary_id, summary FROM summaries WHERE customer_id = ?",
                (customer_id,))
                if any(v in r["summary"].casefold() for v in values)]
            if ids:
                self.vectors.delete(ids=[str(i) for i in ids])
            with self.db:
                self.db.executemany("DELETE FROM summaries WHERE summary_id = ?",
                                    [(i,) for i in ids])
                self.db.execute(
                    "DELETE FROM facts WHERE customer_id = ? AND fact_type = ?",
                    (customer_id, fact_type))
            return {"facts": len(values), "summaries": len(ids)}

    def count(self, customer_id):
        """How many records are left. All zeros after 'Forget me'."""
        with self.lock:
            stored = self.vectors.get(
                where={"customer": self._hash(customer_id)}, include=[])
            return {"facts": self._count("facts", customer_id),
                    "summaries": self._count("summaries", customer_id),
                    "vectors": len(stored["ids"])}

    # ---------- helpers ----------

    def _count(self, table, customer_id):
        return self.db.execute(
            f"SELECT COUNT(*) FROM {table} WHERE customer_id = ?",
            (customer_id,)).fetchone()[0]

    @staticmethod
    def _hash(customer_id):
        # Set MEMORY_HASH_KEY to a secret value outside of this demo.
        key = os.environ.get("MEMORY_HASH_KEY", "demo-key").encode()
        return hmac.new(key, customer_id.encode(), hashlib.sha256).hexdigest()
