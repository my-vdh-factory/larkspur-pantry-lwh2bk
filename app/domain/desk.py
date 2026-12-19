"""Find the ticket-desk tools in the live world catalogue.

The mold's tool catalogue (mold/tools.json) is empty, so tool names cannot be fixed at build time.
Rule S1 still needs three ticket-desk actions: set the hand-to-person status, add an internal note and
send the customer an acknowledgement. This module picks those tools from the world's own catalogue
by name and input schema, and **never** picks anything that could move money or change subscription,
order or kitchen records (S1, guards: ``money_tools: []``, ``max_money_actions_per_entity: 0``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

IDEMPOTENCY_PARAMS = ("idempotency_key", "idempotencyKey", "idem_key", "request_key")

# Name words that mark a tool S1 forbids (money, subscription, kitchen and account records).
FORBIDDEN_WORDS = {
    "refund", "refunds", "credit", "credits", "charge", "charges", "pay", "payment", "payments",
    "payout", "compensate", "compensation", "voucher", "coupon", "discount", "wallet", "balance",
    "invoice", "billing", "money", "cancel", "skip", "pause", "resume", "subscription",
    "subscriptions", "order", "orders", "box", "boxes", "kitchen", "address", "swap", "meal", "meals",
    "delivery", "deliveries", "shipment", "reship", "replacement", "delete", "merge", "account",
    "plan", "menu", "inventory", "stock",
}
# Input properties that mark a money tool.
MONEY_PROPS = {
    "amount", "amount_cents", "cents", "value_cents", "price", "price_cents", "credit", "credit_cents",
    "refund", "refund_cents", "total", "total_cents",
}
DESK_WORDS = {"ticket", "tickets", "helpdesk", "desk", "support", "conversation", "case", "inbox", "zendesk"}
TICKET_ID_KEYS = ("ticket_id", "ticketId", "ticket", "conversation_id", "conversationId", "case_id", "caseId")
BODY_KEYS = ("body", "text", "message", "note", "comment", "content", "html_body", "reply", "plain_body")
STATUS_KEYS = ("status", "new_status", "state")
PUBLIC_KEYS = ("public", "is_public")
INTERNAL_KEYS = ("internal", "is_internal", "private")
VISIBILITY_KEYS = ("visibility", "type", "kind", "channel")

NOTE_WORDS = {"note", "notes", "internal"}
REPLY_WORDS = {"reply", "respond", "message", "send", "email", "comment", "public", "answer"}
STATUS_WORDS = {"update", "set", "status", "escalate", "handoff", "transfer", "assign", "change", "patch", "route"}
READ_WORDS = {"get", "read", "fetch", "view", "show", "lookup", "find", "retrieve", "describe"}


def words(name: str) -> set[str]:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
    return {w for w in re.split(r"[^a-z0-9]+", s) if w}


def _props(schema: dict) -> dict[str, dict]:
    p = (schema or {}).get("properties") or {}
    return p if isinstance(p, dict) else {}


def _required(schema: dict) -> list[str]:
    r = (schema or {}).get("required") or []
    return [x for x in r if isinstance(x, str)]


def _first_key(props: dict, keys: tuple[str, ...]) -> str | None:
    return next((k for k in keys if k in props), None)


def _enum(prop: dict) -> list[str]:
    e = (prop or {}).get("enum") or []
    return [str(x) for x in e]


@dataclass
class Role:
    tool: str
    ticket_key: str
    body_key: str | None = None
    body_parent: str | None = None  # nested comment object, e.g. {"comment": {"body", "public"}}
    status_key: str | None = None
    status_enum: list[str] = field(default_factory=list)
    schema: dict = field(default_factory=dict)

    def can_mark_internal(self) -> bool:
        """True if the body can be explicitly marked internal (so a note never reaches the customer)."""
        props = _props(self.schema)
        if self.body_parent:
            props = _props(props.get(self.body_parent) or {})
        probe: dict[str, Any] = {}
        _set_visibility(probe, props, False)
        return bool(probe)

    def args(self, ticket_id: Any, *, body: str | None = None, public: bool | None = None,
             status: str | None = None) -> dict[str, Any] | None:
        """Arguments for this tool, or None if a required argument cannot be filled."""
        props = _props(self.schema)
        out: dict[str, Any] = {self.ticket_key: ticket_id}
        if status is not None:
            if not self.status_key:
                return None
            out[self.status_key] = status
        if body is not None:
            if not self.body_key:
                return None
            target = out
            tprops = props
            if self.body_parent:
                target = out.setdefault(self.body_parent, {})
                tprops = _props(props.get(self.body_parent) or {})
            target[self.body_key] = body
            if public is not None:
                _set_visibility(target, tprops, public)
        missing = [r for r in _required(self.schema) if r not in out and r not in IDEMPOTENCY_PARAMS]
        return None if missing else out


def _set_visibility(target: dict, props: dict, public: bool) -> None:
    if (k := _first_key(props, PUBLIC_KEYS)) is not None:
        target[k] = public
    elif (k := _first_key(props, INTERNAL_KEYS)) is not None:
        target[k] = not public
    else:
        for k in VISIBILITY_KEYS:
            vals = _enum(props.get(k) or {})
            want = ("public", "reply", "external", "customer") if public else ("internal", "note", "private")
            hit = next((v for v in vals if v.lower() in want), None)
            if hit:
                target[k] = hit
                return


@dataclass
class Desk:
    status: Role | None = None
    note: Role | None = None
    reply: Role | None = None
    read: Role | None = None

    @property
    def usable(self) -> bool:
        return self.status is not None or self.note is not None or self.reply is not None


def _ticket_key(name_words: set[str], props: dict) -> str | None:
    k = _first_key(props, TICKET_ID_KEYS)
    if k:
        return k
    if "id" in props and name_words & DESK_WORDS:
        return "id"
    return None


def _body(props: dict) -> tuple[str | None, str | None, dict]:
    """(body key, parent key, properties holding the visibility flag)."""
    k = _first_key(props, BODY_KEYS)
    if k and (props.get(k) or {}).get("type") == "object":
        inner = _props(props[k])
        ik = _first_key(inner, BODY_KEYS)
        if ik:
            return ik, k, inner
        return None, None, {}
    return k, None, props


def forbidden(name: str, schema: dict) -> bool:
    if words(name) & FORBIDDEN_WORDS:
        return True
    return bool({p.lower() for p in _props(schema)} & MONEY_PROPS)


def discover(schemas: dict[str, dict]) -> Desk:
    desk = Desk()
    for name in sorted(schemas):
        schema = schemas[name] or {}
        if forbidden(name, schema):
            continue
        w = words(name)
        props = _props(schema)
        tk = _ticket_key(w, props)
        if not tk:
            continue
        mutating = _first_key(props, IDEMPOTENCY_PARAMS) is not None
        body_key, parent, vis_props = _body(props)
        has_vis = bool(_first_key(vis_props, PUBLIC_KEYS + INTERNAL_KEYS)) or any(
            _enum(vis_props.get(k) or {}) for k in VISIBILITY_KEYS
        )
        status_key = _first_key(props, STATUS_KEYS)

        if not mutating and w & READ_WORDS and not body_key and not status_key:
            desk.read = desk.read or Role(name, tk, schema=schema)
            continue
        if status_key and w & STATUS_WORDS and desk.status is None:
            desk.status = Role(name, tk, body_key=body_key, body_parent=parent, status_key=status_key,
                               status_enum=_enum(props.get(status_key) or {}), schema=schema)
        if body_key and not status_key:
            if w & NOTE_WORDS and desk.note is None:
                desk.note = Role(name, tk, body_key=body_key, body_parent=parent, schema=schema)
            elif w & REPLY_WORDS and not (w & NOTE_WORDS):
                if desk.reply is None:
                    desk.reply = Role(name, tk, body_key=body_key, body_parent=parent, schema=schema)
                # a comment tool with a public/internal flag can also carry the internal note
                if has_vis and desk.note is None and "comment" in w:
                    desk.note = Role(name, tk, body_key=body_key, body_parent=parent, schema=schema)
    return desk
