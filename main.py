from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException
import sqlite3
import approval
from pydantic import BaseModel, Field

from audit import append_audit_entry, get_latest_audit_entries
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
    approval_token: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{43}$")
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
        try:
            allowed = routed == payload.intent and approval.consume(
                payload.approval_token, payload.intent, payload.text
            )
        except (sqlite3.Error, OSError):
            raise HTTPException(503, "Approval store unavailable") from None
        if not allowed:
            raise HTTPException(403, "Action not authorized")
    result = {
        "schedule": "Simulated scheduling action completed.",
        "reschedule": "Simulated rescheduling action completed.",
        "cancel": "Simulated cancellation action completed.",
        "no_action": "No action performed.",
    }[payload.intent]
    saved_entry = append_audit_entry(
        {
            "intent": payload.intent,
            "text": payload.text,
            "result": result,
        }
    )
    return ExecuteResponse(
        status="ok",
        intent=payload.intent,
        result=result,
        audit_entry=saved_entry,
    )


@app.get("/audit")
def audit() -> list[dict]:
    return get_latest_audit_entries(limit=50)
