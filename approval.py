"""Local operator approval for a single simulation. Never expose issue over HTTP."""
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

DB = Path("data/approvals.sqlite3")
ACTIONS = ("cancel", "schedule", "reschedule")
TTL = 120


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def issue(action, text):
    if action not in ACTIONS or not 1 <= len(text) <= 500:
        raise ValueError("invalid approval")
    token = secrets.token_urlsafe(32)
    DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS approvals "
                   "(id BLOB PRIMARY KEY, action TEXT, message TEXT, issued REAL)")
        now = time.time()
        db.execute("DELETE FROM approvals WHERE issued <= ?", (now - TTL,))
        db.execute("INSERT INTO approvals VALUES(?,?,?,?)",
                   (digest(token), action, text, now))
    return token


def consume(token, action, text):
    if action not in ACTIONS or not token or not DB.exists():
        return False
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        deleted = db.execute("DELETE FROM approvals WHERE id=? AND action=? AND message=? "
                             "AND issued<=? AND issued>?",
                             (digest(token), action, text, now, now - TTL))
        return deleted.rowcount == 1


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("text")
    args = parser.parse_args()
    print(json.dumps(vars(args), ensure_ascii=True))
    if input("Type the action again to approve this simulation for 120s > ") == args.action:
        print(issue(args.action, args.text))
