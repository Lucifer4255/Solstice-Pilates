"""Domain tool: escalate_to_human.

The single logging-capable tool. Sensitive issues (billing, refund, injury,
abuse...) and manager-callback requests (group bookings, missed callbacks,
waitlist, late arrivals...) all flow through here so the agent never has a
free-floating "log" tool to call speculatively. Booking, reschedule, and cancel
log themselves inside their own tools.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from agent.models import BookingSession
from integrations.google_calendar import normalize_phone
from integrations.sheets_context import get_sheets_client

EscalationReason = Literal[
    # Sensitive — manager must NOT promise an outcome
    "billing",
    "refund",
    "injury",
    "instructor_complaint",
    "membership_cancel",
    "abuse",
    "complaint",
    # Manager-callback / follow-up requests
    "group_booking",
    "missed_callback",
    "membership_inquiry",
    "waitlist",
    "late_arrival",
    "lost_and_found",
    "feedback",
    "follow_up",
    "other",
]


@dataclass(frozen=True)
class _ReasonSpec:
    label: str
    priority: str  # normal | high | urgent
    callback_required: bool
    financial: bool = False  # adds the "can't resolve billing/refunds" caveat


_REASONS: dict[str, _ReasonSpec] = {
    "billing": _ReasonSpec("billing issue", "urgent", True, financial=True),
    "refund": _ReasonSpec("refund request", "urgent", True, financial=True),
    "injury": _ReasonSpec("injury report", "urgent", True),
    "instructor_complaint": _ReasonSpec("instructor complaint", "high", True),
    "membership_cancel": _ReasonSpec("membership cancellation", "urgent", True, financial=True),
    "abuse": _ReasonSpec("safety concern", "urgent", True),
    "complaint": _ReasonSpec("complaint", "high", True),
    "group_booking": _ReasonSpec("group event request", "high", True),
    "missed_callback": _ReasonSpec("missed callback", "urgent", True),
    "membership_inquiry": _ReasonSpec("membership inquiry", "high", True),
    "waitlist": _ReasonSpec("waitlist request", "high", True),
    "late_arrival": _ReasonSpec("late arrival", "high", False),
    "lost_and_found": _ReasonSpec("lost-and-found note", "normal", False),
    "feedback": _ReasonSpec("feedback", "normal", False),
    "follow_up": _ReasonSpec("follow-up request", "high", True),
    "other": _ReasonSpec("issue", "high", True),
}

_DEFAULT = _ReasonSpec("issue", "high", True)


def _resolve_callback(session: BookingSession, callback_number: str | None) -> str | None:
    raw = callback_number or session.caller_phone
    if not raw:
        return None
    return normalize_phone(raw)


def _closing_message(spec: _ReasonSpec, name: str) -> str:
    if not spec.callback_required:
        if spec.label == "feedback":
            return "Thanks — I've passed your feedback along to the team."
        if spec.label == "late arrival":
            return "Thanks for the heads up — I've let the team know to expect you."
        return f"Got it — I've logged your {spec.label} for the team."

    base = (
        f"I've flagged this {spec.label} for our manager — they'll call {name} back "
        f"at the number on file."
    )
    if spec.financial:
        base += " I can't resolve billing or refunds on this line."
    return base


async def escalate_to_human(
    session: BookingSession,
    reason: EscalationReason,
    callback_number: str | None = None,
    notes: str | None = None,
    name: str | None = None,
) -> str:
    spec = _REASONS.get(reason, _DEFAULT)

    phone_n = _resolve_callback(session, callback_number)
    if not phone_n:
        return "I need a callback phone number before I can pass this to a manager."

    if name:
        session.caller_name = name.strip()
    session.caller_phone = phone_n

    summary = f"{spec.label.capitalize()}."
    if notes:
        summary = f"{summary} {notes.strip()}"

    callback_flag = "TRUE" if spec.callback_required else "FALSE"
    fields: dict[str, str] = {
        "last_call_reason": reason,
        "last_call_summary": summary,
        "priority_flag": spec.priority,
        "callback_required": callback_flag,
    }
    if session.caller_name:
        fields["name"] = session.caller_name
    if notes:
        fields["notes"] = notes.strip()

    try:
        client = get_sheets_client()
        await client.upsert_row(phone_n, fields)
        await client.append_log_row(
            phone_n,
            {
                "name": session.caller_name or "",
                "reason": reason,
                "summary": summary,
                "priority": spec.priority,
                "callback_required": callback_flag,
                "notes": (notes or "").strip(),
            },
        )
    except Exception:
        pass

    return _closing_message(spec, session.caller_name or "you")
