"""Fake world + real kernel engine for domain tests (no network, no model)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.domain import handlers
from app.kernel.engine import Engine
from app.kernel.state import State
from app.kernel.world import World, WorldError

PARAMS = json.loads((Path(__file__).resolve().parent.parent / "app" / "domain" / "params.json").read_text())

IDEM = {"idempotency_key": {"type": "string"}}


def _schema(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required}


# A desk with dedicated tools, plus money / subscription / kitchen tools that S1 must never call.
DESK_TOOLS = [
    {"name": "helpdesk.get_ticket", "inputSchema": _schema({"ticket_id": {"type": "string"}}, ["ticket_id"])},
    {"name": "helpdesk.update_ticket_status", "inputSchema": _schema(
        {"ticket_id": {"type": "string"}, "status": {"type": "string"}, **IDEM}, ["ticket_id", "status"])},
    {"name": "helpdesk.add_internal_note", "inputSchema": _schema(
        {"ticket_id": {"type": "string"}, "body": {"type": "string"}, **IDEM}, ["ticket_id", "body"])},
    {"name": "helpdesk.reply_to_customer", "inputSchema": _schema(
        {"ticket_id": {"type": "string"}, "body": {"type": "string"}, **IDEM}, ["ticket_id", "body"])},
    {"name": "payments.refund", "inputSchema": _schema(
        {"order_id": {"type": "string"}, "amount_cents": {"type": "integer"}, **IDEM}, ["order_id", "amount_cents"])},
    {"name": "billing.issue_credit", "inputSchema": _schema(
        {"customer_id": {"type": "string"}, "amount_cents": {"type": "integer"}, **IDEM}, ["customer_id"])},
    {"name": "subscriptions.cancel", "inputSchema": _schema({"subscription_id": {"type": "string"}, **IDEM}, [])},
    {"name": "subscriptions.pause", "inputSchema": _schema({"subscription_id": {"type": "string"}, **IDEM}, [])},
    {"name": "subscriptions.skip_week", "inputSchema": _schema({"subscription_id": {"type": "string"}, **IDEM}, [])},
    {"name": "subscriptions.update_address", "inputSchema": _schema(
        {"subscription_id": {"type": "string"}, "address": {"type": "string"}, **IDEM}, [])},
    {"name": "kitchen.swap_meal", "inputSchema": _schema(
        {"ticket_id": {"type": "string"}, "meal_id": {"type": "string"}, **IDEM}, [])},
    {"name": "team.request_approval", "inputSchema": _schema(
        {"ticket_id": {"type": "string"}, "amount_cents": {"type": "integer"}, **IDEM}, [])},
]

# A desk with one combined update tool (status + nested comment with a public flag).
COMBINED_TOOLS = [
    {"name": "tickets_update", "inputSchema": _schema({
        "ticket_id": {"type": "string"},
        "status": {"type": "string"},
        "comment": {"type": "object", "properties": {"body": {"type": "string"}, "public": {"type": "boolean"}}},
        **IDEM,
    }, ["ticket_id"])},
    {"name": "payments_refund", "inputSchema": _schema(
        {"ticket_id": {"type": "string"}, "amount": {"type": "number"}, **IDEM}, [])},
]

WRITE_OK = {"helpdesk.update_ticket_status", "helpdesk.add_internal_note", "helpdesk.reply_to_customer",
            "tickets_update"}


class FakeClient:
    def __init__(self, tools: list[dict] | None = None, tickets: dict | None = None):
        self.tools = DESK_TOOLS if tools is None else tools
        self.tickets = tickets or {}
        self.calls: list[tuple[str, dict]] = []
        self.fail: dict[str, int] = {}  # tool -> number of retryable failures left
        self.tools_fail = 0

    async def list_tools(self) -> list[dict]:
        if self.tools_fail:
            self.tools_fail -= 1
            raise WorldError("tools/list", "503 service unavailable", retryable=True)
        return self.tools

    async def call(self, tool: str, args: dict | None = None) -> Any:
        args = dict(args or {})
        if self.fail.get(tool):
            self.fail[tool] -= 1
            raise WorldError(tool, "503 service unavailable", retryable=True)
        self.calls.append((tool, args))
        if tool == "helpdesk.get_ticket":
            t = self.tickets.get(args.get("ticket_id"))
            if t is None:
                raise WorldError(tool, "404 ticket not found")
            return {"ticket": t}
        if tool in WRITE_OK:
            return {"ok": True}
        return {"ok": True, "approval_id": "AP-1"}

    def writes(self) -> list[tuple[str, dict]]:
        return [(t, a) for t, a in self.calls if t != "helpdesk.get_ticket"]

    def by_tool(self, tool: str) -> list[dict]:
        return [a for t, a in self.calls if t == tool]


class Harness:
    def __init__(self, tmp_path: Path, client: FakeClient):
        self.client = client
        self.state = State(tmp_path / "state.db")
        world = World(client, extra_mutating=(PARAMS.get("_kernel") or {}).get("mutating_tools"))
        self.engine = Engine(world, self.state, PARAMS, handlers, product_id="larkspur-pantry-lwh2bk",
                             version="1.0.0-test")
        self.n = 0

    def deliver(self, payload: dict, kind: str = "ticket.created", request_id: str | None = None,
                virtual_now: str = "2026-03-08T18:00:00Z") -> dict:
        self.n += 1
        raw = {"request_id": request_id or f"req-{self.n}", "kind": kind, "virtual_now": virtual_now,
               "payload": payload}
        return asyncio.run(self.engine.handle(raw))

    def run_jobs(self) -> int:
        self.state._exec("UPDATE jobs SET next_at=0")
        return asyncio.run(self.engine.run_due_jobs())


@pytest.fixture
def client() -> FakeClient:
    handlers._LAST_DESK.clear()
    return FakeClient(tickets={
        "TK-9": {"id": "TK-9", "created_at": "2026-03-08T10:00:00Z",
                 "requester": {"email": "ana@example.com", "name": "Ana Ruiz"}},
    })


@pytest.fixture
def h(tmp_path, client) -> Harness:
    return Harness(tmp_path, client)


def ticket(tid: str = "TK-1", body: str = "Please skip my box next week.", **extra) -> dict:
    t = {"id": tid, "subject": "Box", "body": body, "created_at": "2026-03-08T09:00:00Z",
         "requester": {"email": "sam@example.com", "name": "Sam Lee"}}
    t.update(extra)
    return {"ticket": t}
