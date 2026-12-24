# Chat Audit API Service

Simple FastAPI service with:

- `POST /chat` for rule-based intent detection (`schedule | reschedule | cancel | no_action`)
- `POST /execute` for simulated action execution + audit logging
- `GET /audit` for latest 50 audit entries

## Run steps (exact)

```bash
python3 -m pip install -U pip
python3 -m pip install -r requirements.txt
python3 -m uvicorn main:app --reload --port 8000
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

This branch changes the simulation contract. A classification does not grant permission. For schedule, reschedule and cancel, a local operator must review the exact request and issue a one-use bearer token in a separate terminal in the same working directory as the loopback server. Only use synthetic examples.

```sh
python approval.py cancel "Cancel my appointment"
```

Read the escaped preview and type the exact action again. Paste the printed token into the local request within 120 seconds. Keep it out of shell history and logs.

```json
{"intent":"cancel","text":"Cancel my appointment","approval_token":"REPLACE_WITH_OPERATOR_TOKEN"}
```

The service independently reroutes the text and requires a matching action and exact text in the SQLite grant store. One transaction consumes the token before simulation. A later failure burns the token. A denied request writes no success entry. The no_action path has no appointment effect and requires no grant. The existing JSONL audit stores simulated outcomes and message text. It never stores the approval token field.

Run `python -m unittest -v test_approval` for a real loopback HTTP check against a temporary store. Run `python -m unittest` for all tests.

**NOT YET ACCEPTED** for patient data or real scheduling. This is a local simulator only. It assumes a trusted operator, trusted local clock and private working directory. Same-user processes can mint or edit approvals. There is no authenticated patient identity, tenant scope, external key custody, rate limiting or transactional coupling of audit and external actions. Anyone with local HTTP access can read the audit. Keep the service on loopback.

### GET /audit

Returns the latest 50 audit entries as JSON.

## Docs

After running the server:

- Swagger UI: `http://127.0.0.1:8000/docs`
