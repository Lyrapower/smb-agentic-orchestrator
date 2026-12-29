from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException
import sqlite3
import approval
from pydantic import BaseModel, Field

from router import route_intent


Intent = Literal["schedule", "reschedule", "cancel", "no_action"]

app = FastAPI(title="Chat Audit API Service")


class ChatRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500, description="User message text")


class ChatResponse(BaseModel):
    intent: Intent
    reason: str
    text: str


class ExecuteRequest(BaseModel, extra="forbid"):
    approval_token: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{118}$")
    intent: Intent
    text: str = Field(..., min_length=1, max_length=500)


class ExecuteResponse(BaseModel):
    status: str
    intent: Intent
    result: str
    audit_entry: dict


@app.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    intent, reason = route_intent(payload.text)
    return ChatResponse(intent=intent, reason=reason, text=payload.text)


@app.post("/execute", response_model=ExecuteResponse)
def execute(payload: ExecuteRequest) -> ExecuteResponse:
    if payload.intent != "no_action":
        routed, _ = route_intent(payload.text)
        if routed != payload.intent:
            raise HTTPException(403, "Action not authorized")
    try:
        saved_entry = approval.consume(payload.approval_token, payload.intent, payload.text)
    except (sqlite3.Error, OSError):
        raise HTTPException(503, "Approval store unavailable") from None
    if not saved_entry:
        raise HTTPException(403, "Action not authorized")
    return ExecuteResponse(status="ok", intent=payload.intent,
                           result=saved_entry["result"], audit_entry=saved_entry)


@app.get("/audit")
def audit() -> list[dict]:
    try:
        return approval.latest()
    except (sqlite3.Error, OSError, ValueError):
        raise HTTPException(503, "Audit store unavailable") from None


class ReceiptQuery(BaseModel, extra="forbid"):
    reference: str = Field(pattern=r"^[0-9a-f]{64}$")


@app.post("/receipt")
def receipt_query(query: ReceiptQuery):
    from receipt import lookup
    try:
        row = lookup(approval.DB, query.reference)
    except (sqlite3.Error, OSError, ValueError, TypeError, AttributeError):
        raise HTTPException(503, "Receipt unavailable") from None
    if row is None:
        raise HTTPException(404, "Unknown outcome")
    return row
