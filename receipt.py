"""Read-only reconciliation. No API import or authorization consumption."""
import base64
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def reference(token):
    return hashlib.sha256(b"sim.receipt.v1\0" + token.encode("ascii")).hexdigest()


def lookup(path, ref):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute("""
            SELECT r.grant_id, r.digest, e.payload, s.id
            FROM receipts r LEFT JOIN events e ON e.grant_id=r.grant_id
            LEFT JOIN spent s ON s.id=r.grant_id WHERE r.ref=?
        """, (ref,)).fetchall()
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError("ambiguous")
    grant, digest, payload, spent = rows[0]
    if not payload or spent != grant or hashlib.sha256(payload.encode()).digest() != digest:
        raise ValueError("inconsistent store")
    return dict(scope="simulation", reference=ref, grant=grant.hex(),
                event=json.loads(payload), status="recorded")


def verify(path, pin, request):
    token = request["approval_token"]
    action, text = request["intent"], request["text"]
    expected = {"schedule": "Simulated scheduling action completed.",
                "reschedule": "Simulated rescheduling action completed.",
                "cancel": "Simulated cancellation action completed."}[action]
    raw = base64.b64decode(token + "==", altchars=b"-_", validate=True)
    if len(raw) != 88 or base64.urlsafe_b64encode(raw).decode().rstrip("=") != token:
        raise ValueError("bad token")
    header = raw[:24]
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pin))
    key.verify(raw[24:], b"appointment.simulation.v1\0" + header +
               json.dumps([action, text], ensure_ascii=True, separators=(",", ":")).encode())
    row = lookup(path, reference(token))
    if not row:
        return None
    if row["grant"] != hashlib.sha256(header).hexdigest():
        raise ValueError("wrong grant")
    e = row["event"]
    stamp = datetime.fromisoformat(e["timestamp"])
    issued = int.from_bytes(header[:8], "big")
    if (stamp.tzinfo is None or not issued <= stamp.timestamp() < issued+120 or
            e != dict(timestamp=e["timestamp"], intent=action, text=text, result=expected)):
        raise ValueError("wrong event")
    return row


if __name__ == "__main__":
    try:
        row = verify(Path(sys.argv[1]), sys.argv[2], json.load(sys.stdin))
    except (ValueError, InvalidSignature, OSError, sqlite3.Error, KeyError,
            TypeError, IndexError, AttributeError, OverflowError):
        print('{"status":"unverified"}')
        sys.exit(2)
    print(json.dumps(row or {"status": "unknown"}))
    sys.exit(0 if row else 1)
