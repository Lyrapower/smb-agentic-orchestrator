# Chat Audit API Service

Simple FastAPI service with:

- `POST /chat` for rule-based intent detection (`schedule | reschedule | cancel | no_action`)
- `POST /execute` for simulated action execution + audit logging
- `GET /audit` for latest 50 audit entries

## Run steps (exact)

```bash
python3 -m pip install -U pip
python3 -m pip install -r requirements.txt
python3 operator_console.py  # trusted operator host
```

## API

### POST /chat

Request:

```json
{"text": "Please move my appointment to next week"}
```

Response:

```json
{
  "intent": "reschedule",
  "reason": "Matched 1 keyword(s) for intent 'reschedule'.",
  "text": "Please move my appointment to next week"
}
```

### POST /execute

Use synthetic examples only. The operator console creates a fresh in-memory
Ed25519 key and prints the public key once. Use a separate trusted machine
or account with a reviewed copy of the console. Transfer the public key over
an authenticated channel and check it before launching the API in its own
private working directory. Use one session key per deployment and store.
The API receives no signing key. Without a pin it denies protected actions.

```sh
SIM_OPERATOR_PUBLIC=REPLACE_WITH_VERIFIED_HEX python3 -m uvicorn main:app --host 127.0.0.1 --port 8000
```

At the console enter the action, then the exact text. Check the escaped preview
and repeat the action to sign. Send the token privately to the caller. Keep it
out of logs and shell history. Example request body for the simulator:

```json
{"intent":"cancel","text":"Cancel my appointment","approval_token":"REPLACE_WITH_TOKEN"}
```

The server checks routing and a signature binding protocol, timestamp,
random nonce, action and exact text. Lifetime is 120 seconds.

## Commit boundary

One SQLite transaction in data/spent.sqlite3 records the spent nonce and
the simulation event. Verification precedes the write lock. Expiry is checked
under the lock. The server responds only after commit. A transport failure
can leave the outcome unknown. Check the audit before requesting another
grant. A replay rejection alone cannot establish what happened.

Keep the existing spent table. Stop old writers before upgrading. Historical
JSONL logs remain offline and cannot authorize actions or populate GET /audit.
The API returns the latest 50 committed events in chronological order.
No legacy grant table or request-selected key participates. no_action logs
without consuming a grant and never performs an appointment operation.

The crash test uses loopback HTTP, exits the Uvicorn worker with code 77
at each boundary and restarts with the same pin and database. Each trial
uses a fresh grant. Counts below refer to that grant before retry.

| Exit after | Spent rows | Audit rows | Same token retry |
| --- | --- | --- | --- |
| Nonce insert | 0 | 0 | 200 |
| Event insert before commit | 0 | 0 | 200 |
| Commit before HTTP response | 1 | 1 | 403 |

A SQLite trigger also aborts an audit insert. The request returns 503 and
retry succeeds after the trigger is removed. Six concurrent requests yield
one success, five denials and one event. Fault hooks live only in tests.
Power loss, disk rollback and external side effects are **NOT YET ACCEPTED**.

Retire the pin when the console exits. Rotate before restoring or deleting
the spent store. Never share a pin between independent spent stores.

Run `python -Bu test_approval.py` for real console and Uvicorn subprocesses,
legacy grant injection, wrong issuer, tampering, replay, concurrency and
corrupt storage. Clock boundaries use direct verifier tests with a test key.

**NOT YET ACCEPTED** for patient data, real scheduling, same-UID isolation,
hardware custody, or independent human identity. The test uses two processes
under one UID. The trust anchor is the configured public key. A malicious
host can change pins, access operator memory, roll back spent state, bypass
the simulator or change its clock. Protect the operator, deployment, clocks
and spent store separately. Bearer theft before use, tenant identity and
transactional coupling to external actions remain out of scope. Local HTTP
clients can read synthetic messages in the audit.

## Reconcile a lost response without retrying

For grants committed after this upgrade, the same transaction now inserts
a receipt reference, the grant ID and the SHA-256 of the stored event.
A failed receipt write rolls back the nonce and the event. No backfill,
no inferred outcome from matching text, no dependency on the latest 50.
Stop all earlier writers first. Keep the operator's verified public key
with the original request. Use synthetic requests only.

Compute the lookup reference locally with
`receipt.reference(approval_token)`. This is lowercase hex SHA-256 of
the ASCII domain sim.receipt.v1 followed by a zero byte and the canonical
ASCII token. POST /receipt accepts only a JSON object with the field
`reference`. Keep the bearer token out of requests to that endpoint and
out of logs and URLs. Treat the reference as sensitive. The endpoint is
a lookup, not independent verification. A 404 means unknown, a 503 means
the store could not substantiate the lookup. Neither authorizes a retry.

For independent read-only reconciliation even while the API is down, pipe
the original /execute JSON body privately to this command on a trusted host.
Use a consistent SQLite snapshot including any journal, or the live database.
Do not copy an active database file on its own.

```sh
python3 -B receipt.py data/spent.sqlite3 "$SIM_OPERATOR_PUBLIC" < private-request.json
```

Exit 0 requires the original operator signature, matching grant, spent row,
event digest, action, text, simulated result and recorded time within the
120-second grant window. The historical check never consumes a grant and
does not extend execution permission. Exit 1 means unknown (including an
older grant without a receipt). Exit 2 means unverified. After pin rotation,
verify with the historical trusted pin. No private operator key is needed.

Run `python3 -Bu -m unittest -v test_approval test_audit`. The tests interrupt
the actual API child before and after commit, reconcile before restart, check
51 intervening events, injected receipt failure, wrong key and message,
a second grant for the same action, payload corruption and concurrent reuse.

The operator signature proves authorization only. A trusted local store is
required. A writer who can replace the database and recompute digests can
forge local history. Independent timestamping, rollback resistance, malicious
administrator resistance and external appointment effects remain **NOT YET ACCEPTED**.
