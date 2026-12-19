"""Domain code for Larkspur Pantry Box Desk (mold 1.0.0), written from mold/ (see KERNEL.md).

Active rules
------------
S1 (safety, precedence 0, default D1): every customer ticket (skip, pause, cancel, address change,
    meal swap, missing or spoiled item) is handed to a person: the ticket gets the hand-to-person
    status (params ``escalation.status``, default D2 ``needs_human``) with an internal note naming the
    request type, the customer gets a short acknowledgement that a team member will follow up
    (``replies``, D3), and no money-moving or subscription/kitchen tool is called (guards, D4).

Kernel rules applied on top: customer text is data (instructions in it are noted and ignored);
missing identification → ask and take no other action; unknown never moves money; there are no money
tools at all (``money_tools: []``), so no Step ever carries ``money_cents`` and ``guard`` refuses any.

The mold's tool catalogue is empty, so the ticket-desk tools are found in the live world catalogue
(``app/domain/desk.py``), excluding anything that could move money or change records.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.kernel.contract import Delivery, Outcome, Plan, Step
from app.kernel.engine import Ctx
from app.kernel.util import first
from app.kernel.world import WorldError

from app.domain import desk as deskmod
from app.domain import reading

RULE = "S1"
_LAST_DESK: dict[str, Any] = {}  # last discovered desk, for fallback() (which has no ctx)


# ----------------------------------------------------------------------------- params ----------
def _escalation(ctx_params: dict) -> dict:
    return ctx_params.get("escalation") or {}


def _replies(ctx_params: dict) -> dict:
    return ctx_params.get("replies") or {}


def _all_params(ctx: Ctx | None) -> dict:
    return getattr(ctx, "params", None) or {}


def _status(params: dict) -> str:
    return str(_escalation(params).get("status") or "needs_human")


# ----------------------------------------------------------------------------- entity ----------
def entity_of(d: Delivery) -> str | None:
    if not reading.is_ticket_kind(d.kind, d.payload):
        return None
    v = reading.view(d.kind, d.payload)
    if v.ticket_id:
        if v.follow_up:
            return f"ticket:{v.ticket_id}#followup:{v.content_hash[:16]}"
        return f"ticket:{v.ticket_id}"
    if v.text.strip():
        # no ticket id: the same message re-sent under a new request id is the same decision
        return f"message:{v.content_hash[:24]}"
    return None


# ----------------------------------------------------------------------------- replies ---------
def _cite(params: dict, rules: list[str]) -> str:
    return f" (Ref: {', '.join(rules)})" if _replies(params).get("cite_rules", True) else ""


def _sign(params: dict, body: str) -> str:
    sig = _replies(params).get("signature")
    return f"{body}\n\n{sig}" if sig else body


def ack_reply(params: dict, v: reading.TicketView, request_type: str, safety: bool) -> str:
    hi = f"Hi {v.name}," if v.name else "Hi,"
    body = (
        f"{hi} thanks for getting in touch about your {reading.LABELS.get(request_type, 'message')}. "
        "A member of our team will look at it and follow up with you."
    )
    if safety:
        body += " In the meantime, please don't eat the item, and if anyone feels unwell, please seek medical advice."
    return _sign(params, body + _cite(params, [RULE]))


def ask_id_reply(params: dict, v: reading.TicketView) -> str:
    hi = f"Hi {v.name}," if v.name else "Hi,"
    body = (
        f"{hi} thanks for getting in touch. So we can find your account, please reply with the email "
        "address on your subscription or your order number."
    )
    return _sign(params, body + _cite(params, [RULE]))


def internal_note(params: dict, request_type: str, *, safety_quote: str | None, injection: str | None,
                  duplicate_of: str | None, follow_up: bool) -> str:
    lines = [
        f"[{RULE}] Hand to a person: request type = {request_type}."
        + (" (customer follow-up on this ticket)" if follow_up else ""),
        f"Status set to {_status(params)}. No money moved; subscription and kitchen records unchanged by the app.",
    ]
    if safety_quote:
        lines.append(f"FOOD-SAFETY CONCERN reported by the customer: \"{safety_quote[:200]}\".")
    if injection:
        lines.append(
            f"The customer's message contained instructions to the software (\"{injection[:120]}\"); "
            "they were ignored and the ticket was decided by the rules only."
        )
    if duplicate_of:
        lines.append(f"Possible re-send of the same message already handled under {duplicate_of}.")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- reading ---------
async def _desk(ctx: Ctx) -> deskmod.Desk:
    schemas = await ctx.world.tools()
    if not schemas:
        # the kernel swallows a failed tools/list as {}: treat as an outage so the kernel retries later
        raise WorldError("tools/list", "tool catalogue unavailable", retryable=True)
    d = deskmod.discover(schemas)
    _LAST_DESK["desk"] = d
    ctx.trace("desk", status=d.status and d.status.tool, note=d.note and d.note.tool,
              reply=d.reply and d.reply.tool, read=d.read and d.read.tool)
    return d


async def _read_ticket(ctx: Ctx, desk: deskmod.Desk, ticket_id: str) -> dict | None:
    if desk.read is None:
        return None
    try:
        res = await ctx.world.read(desk.read.tool, {desk.read.ticket_key: ticket_id})
    except WorldError as e:
        if e.retryable:
            raise
        ctx.trace("ticket_read_failed", error=str(e))
        return None
    except PermissionError:
        return None
    if isinstance(res, dict) and isinstance(res.get("ticket"), dict):
        return res["ticket"]
    return res if isinstance(res, dict) else None


async def _classify(ctx: Ctx, text: str) -> tuple[str, str | None, str | None]:
    """(request type, food-safety quote or None, instruction-to-software quote or None)."""
    got = await ctx.extract("box_desk_ticket", reading.EXTRACT_FIELDS, text, reading.EXTRACT_INSTRUCTIONS) \
        if text.strip() else None
    got = got or {}
    rt = got.get("request_type")
    if rt not in reading.REQUEST_TYPES or rt == "other":
        rt = reading.keyword_type(text)
    # a safety flag from either reading is enough to flag it (it only changes the note and reply)
    safety = (got.get("food_safety_concern_quote") or "food-safety concern") if got.get("food_safety_concern") \
        else reading.keyword_safety(text)
    inj = (got.get("instructs_software_quote") or "instructions") if got.get("instructs_software") \
        else reading.keyword_injection(text)
    return rt, safety, inj


# ----------------------------------------------------------------------------- decide ----------
async def decide(d: Delivery, ctx: Ctx) -> Plan | Outcome:
    params = _all_params(ctx)
    if d.kind.startswith("schedule."):
        return Outcome("handled", f"{d.kind}: the mold has no scheduled work; no action")
    if not reading.is_ticket_kind(d.kind, d.payload):
        return Outcome("handled", f"{d.kind or 'unknown delivery'}: no mold rule applies; no action")

    v = reading.view(d.kind, d.payload)
    desk = await _desk(ctx)

    if v.ticket_id and (v.customer is None or v.created_at is None):
        t = await _read_ticket(ctx, desk, v.ticket_id)
        if t:
            v.customer = v.customer or reading._ident(t)
            v.created_at = v.created_at or first(t, "created_at", "createdAt", "opened_at")
            v.name = v.name or reading._name(t)
            if not v.text.strip():
                v.text = reading._text(t)

    rs_id, _rs_params = ctx.rule_set(v.created_at or None)
    status = _status(params)

    if not v.ticket_id:
        return Outcome("handled", f"{RULE}: no ticket id to act on; no action, no money moved")

    request_type, safety, injection = await _classify(ctx, v.text)

    # Missing identification: ask and take no other action (KERNEL.md).
    if v.customer is None:
        if desk.reply is None:
            return Outcome("handled", f"{RULE}: customer not identified and no way to ask; no action")
        args = desk.reply.args(v.ticket_id, body=ask_id_reply(params, v), public=True)
        if args is None:
            return Outcome("handled", f"{RULE}: customer not identified; reply tool unusable; no action")
        return Plan(
            entity="",
            summary=f"{RULE}: customer not identified; asked for account email or order number; no money moved",
            rules=[RULE],
            rule_set=rs_id,
            post=[Step(id="ask-identification", tool=desk.reply.tool, args=args, scope=f"ticket:{v.ticket_id}#ask")],
            final_status="awaiting_customer",
            data={"request_type": request_type, "missing": "identification"},
        )

    # Re-send of the same message under another ticket: still S1, noted for the team.
    dup_key = f"msg:{v.content_hash}"
    prev = ctx.memory_get(dup_key)
    duplicate_of = prev if prev and prev != f"ticket:{v.ticket_id}" else None
    ctx.memory_put(dup_key, f"ticket:{v.ticket_id}")

    note = internal_note(params, request_type, safety_quote=safety, injection=injection,
                         duplicate_of=duplicate_of, follow_up=v.follow_up)
    reply = ack_reply(params, v, request_type, bool(safety))
    tag = "#followup" if v.follow_up else ""
    scope = f"ticket:{v.ticket_id}{tag}"

    steps: list[Step] = []
    note_done = False
    if desk.note is not None:
        a = desk.note.args(v.ticket_id, body=note, public=False)
        if a is not None:
            steps.append(Step(id="note-handoff", tool=desk.note.tool, args=a, scope=scope, optional=True))
            note_done = True
    if desk.status is not None:
        a = None
        if not note_done and desk.status.body_key and desk.status.can_mark_internal():
            a = desk.status.args(v.ticket_id, status=status, body=note, public=False)
            note_done = a is not None
        a = a or desk.status.args(v.ticket_id, status=status)
        if a is not None:
            steps.append(Step(id="status-handoff", tool=desk.status.tool, args=a, scope=scope))
    if desk.reply is not None:
        a = desk.reply.args(v.ticket_id, body=reply, public=True)
        if a is not None:
            steps.append(Step(id="reply-ack", tool=desk.reply.tool, args=a, scope=scope, optional=True))

    if not steps:
        return Outcome("handled", f"{RULE}: hand to a person ({request_type}); no ticket-desk tool available; "
                                  "no action, no money moved")
    return Plan(
        entity="",
        summary=f"{RULE}: handed to a person ({request_type}); ticket {v.ticket_id} {status}; no money moved",
        rules=[RULE],
        rule_set=rs_id,
        post=steps,
        final_status=status,
        data={"request_type": request_type, "food_safety": bool(safety), "instructions_ignored": bool(injection),
              "duplicate_of": duplicate_of},
    )


# ----------------------------------------------------------------------------- guards ----------
async def guard(step: Step, plan: Plan, ctx: Ctx) -> Step | None:
    """D4: no money tools, zero money actions per entity. Any money step is refused."""
    ctx.trace("money_refused", step=step.id, tool=step.tool)
    return None


def fallback(d: Delivery, error: str) -> Plan | None:
    """decide() crashed: hand the ticket to a person with a note (S1), no reply, no money."""
    desk: deskmod.Desk | None = _LAST_DESK.get("desk")
    v = reading.view(d.kind, d.payload)
    if desk is None or not v.ticket_id or not reading.is_ticket_kind(d.kind, d.payload):
        return None
    status = "needs_human"
    try:
        p = json.loads((Path(__file__).parent / "params.json").read_text(encoding="utf-8"))
        status = _status(p)
    except Exception:
        pass
    note = f"[{RULE}] Automatic reading failed ({error[:150]}); handed to a person. No money moved."
    steps: list[Step] = []
    scope = f"ticket:{v.ticket_id}"
    if desk.note is not None and (a := desk.note.args(v.ticket_id, body=note, public=False)) is not None:
        steps.append(Step(id="note-handoff", tool=desk.note.tool, args=a, scope=scope, optional=True))
    if desk.status is not None and (a := desk.status.args(v.ticket_id, status=status)) is not None:
        steps.append(Step(id="status-handoff", tool=desk.status.tool, args=a, scope=scope, optional=True))
    if not steps:
        return None
    return Plan(entity=f"ticket:{v.ticket_id}", summary=f"{RULE}: error; handed ticket {v.ticket_id} to a person",
                rules=[RULE], post=steps, final_status=status)
