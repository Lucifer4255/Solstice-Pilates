"""PydanticAI adapter: registers escalation domain tool with the agent."""

from __future__ import annotations

import agent.core as _core
from pydantic_ai import RunContext

from agent.models import BookingSession
from tools.escalate import EscalationReason
import tools.escalate as _escalate


@_core._agent.tool
async def escalate_to_human(
    ctx: RunContext[BookingSession],
    reason: EscalationReason,
    callback_number: str | None = None,
    notes: str | None = None,
    name: str | None = None,
) -> str:
    """Flag an issue or callback request for a studio manager — the ONLY logging tool.

    Booking, reschedule, and cancel already record themselves; do NOT call this for
    those. Call this (and only this) when something must be written down for a manager:

    Sensitive (you must NOT promise an outcome): billing, refund, injury,
    instructor_complaint, membership_cancel, abuse, complaint.

    Callback / follow-up requests: group_booking (birthday/private/group events),
    missed_callback (caller says a manager never called back), membership_inquiry,
    waitlist, late_arrival, lost_and_found, feedback, follow_up.

    Never call this speculatively — only when the caller actually raises one of these.
    Collect a callback number first if missing (not needed only for feedback/late_arrival
    when one is already in session). Pass the caller's name via `name` when known.

    Priority and whether a callback is required are set automatically from reason — do
    not try to downgrade urgent cases.

    Args:
        reason: Category — see lists above (e.g. billing, group_booking, missed_callback).
        callback_number: Best number for manager callback. Omit if already in session.
        notes: Optional detail (what happened, party size, original request, injury, etc.).
        name: Caller name if known. Ask for it when the conversation allows, but do not
            block an urgent escalation if only the callback number is available.
    """
    return await _escalate.escalate_to_human(ctx.deps, reason, callback_number, notes, name)
