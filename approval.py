"""Verification and single consumption only. Pin the public key before import."""
import base64
import hashlib
import json
import os
import sqlite3
from receipt import reference
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

DB = Path("data/spent.sqlite3")
ACTIONS = ("cancel", "schedule", "reschedule")
TTL = 120
PIN = os.environ.get("SIM_OPERATOR_PUBLIC", "")
KEY = Ed25519PublicKey.from_public_bytes(bytes.fromhex(PIN)) if PIN else None


def message(header, action, text):
    return b"appointment.simulation.v1\0" + header + json.dumps(
        [action, text], ensure_ascii=True, separators=(",", ":")).encode()


def encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _verify(token, action, text):
    if KEY is None or action not in ACTIONS or not token or len(token) != 118:
        return False
    try:
        raw = base64.b64decode(token + "==", altchars=b"-_", validate=True)
        if len(raw) != 88 or encode(raw) != token:
            return False
        header = raw[:24]
        KEY.verify(raw[24:], message(header, action, text))
    except (InvalidSignature, ValueError):
        return False
    return header


def _prepare(db):
    db.execute("CREATE TABLE IF NOT EXISTS spent (id BLOB PRIMARY KEY)")
    db.execute("""CREATE TABLE IF NOT EXISTS events (
        seq INTEGER PRIMARY KEY, grant_id BLOB UNIQUE REFERENCES spent(id),
        payload TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS receipts (
        ref TEXT PRIMARY KEY, grant_id BLOB NOT NULL UNIQUE REFERENCES events(grant_id),
        digest BLOB NOT NULL)""")


def _append(db, grant_id, entry):
    cursor = db.execute("INSERT INTO events(grant_id,payload) VALUES(?,?)",
                        (grant_id, json.dumps(entry)))
    if cursor.rowcount != 1:
        raise sqlite3.IntegrityError("Missing audit insert")


def consume(token, action, text):
    """Return the committed simulation record, or None for a rejected grant."""
    header = None
    if action != "no_action":
        header = _verify(token, action, text)
        if not header:
            return None
    result = {
        "schedule": "Simulated scheduling action completed.",
        "reschedule": "Simulated rescheduling action completed.",
        "cancel": "Simulated cancellation action completed.",
        "no_action": "No action performed.",
    }[action]
    DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        _prepare(db)
        now = datetime.now(timezone.utc)
        grant_id = None
        if header:
            issued = int.from_bytes(header[:8], "big")
            if not issued <= now.timestamp() < issued + TTL:
                return None
            grant_id = hashlib.sha256(header).digest()
            if db.execute("INSERT INTO spent(id) VALUES(?) ON CONFLICT(id) DO NOTHING",
                          (grant_id,)).rowcount != 1:
                return None
        entry = dict(timestamp=now.isoformat(),
                     intent=action, text=text, result=result)
        _append(db, grant_id, entry)
        if grant_id is not None:
            digest = hashlib.sha256(json.dumps(entry).encode()).digest()
            if db.execute("INSERT INTO receipts VALUES(?,?,?)",
                          (reference(token), grant_id, digest)).rowcount != 1:
                raise sqlite3.IntegrityError("Missing receipt")
    return entry


def latest():
    DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DB)) as db, db:
        _prepare(db)
        rows = db.execute("SELECT payload FROM events ORDER BY seq DESC LIMIT 50")
        return [json.loads(row[0]) for row in rows][::-1]
