"""PydanticAI adapter: registers sheets domain tools with the agent."""

from __future__ import annotations

import agent.core as _core
from pydantic_ai import RunContext

from agent.models import BookingSession
import tools.sheets as _sheets


@_core._agent.tool
async def get_caller_history(
    ctx: RunContext[BookingSession],
    phone: str | None = None,
) -> str:
    """Look up a returning caller in the Contacts sheet by phone number.

    Call this early when you have the caller's phone and want to greet them by name
    or reference their last visit. Stores the result on session context for later turns.

    Args:
        phone: Caller phone in any format. Omit to use phone already in session.
    """
    return await _sheets.get_caller_history(ctx.deps, phone)
