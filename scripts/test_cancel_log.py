"""Manual test: cancellations land in the CancelLog tab.

Books real slots for a test phone, cancels them through the cancel_booking tool
(array path + single path), then reads the CancelLog tab to confirm the rows.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from agent.models import BookingSession
from api.settings import get_settings
from integrations.calendar_context import set_calendar_client
from integrations.google_calendar import (
    GoogleCalendarClient,
    format_slot_line,
    normalize_phone,
    studio_datetime,
)
from integrations.google_sheets import CANCELLOG_RANGE, GoogleSheetsClient
from integrations.sheets_context import set_sheets_client
from tools.calendar import CancelTarget, cancel_booking

TEST_PHONE = "+14155558888"
TEST_NAME = "CancelLog Test"


def banner(label: str) -> None:
    print(f"\n{'='*70}\n  {label}\n{'='*70}")


async def book_open_slot(cal: GoogleCalendarClient, day: date):
    """Book the test phone into the first open slot that day; return the slot."""
    for s in await cal.list_slots_for_day(day):
        if not s.is_full:
            updated = await cal.add_booking(s, TEST_NAME, TEST_PHONE)
            print(f"  booked: {format_slot_line(updated)}")
            return updated
    print(f"  no open slot found on {day}")
    return None


async def read_cancellog(sheets: GoogleSheetsClient) -> list[list[str]]:
    raw = await sheets._run(
        lambda: sheets._service.spreadsheets()
        .values()
        .get(spreadsheetId=sheets._sheet_id, range=CANCELLOG_RANGE)
        .execute()
    )
    return raw.get("values", [])


def cancellog_rows_for_phone(rows: list[list[str]], phone: str) -> list[list[str]]:
    target = normalize_phone(phone)
    return [r for r in rows[1:] if len(r) > 1 and normalize_phone(r[1]) == target]


async def main() -> None:
    settings = get_settings()
    cal = GoogleCalendarClient(
        service_account_json=settings.google_service_account_json,
        calendar_id=settings.google_calendar_id,
    )
    set_calendar_client(cal)
    sheets = GoogleSheetsClient(
        service_account_json=settings.google_service_account_json,
        sheet_id=settings.google_sheet_id,
    )
    set_sheets_client(sheets)

    before = cancellog_rows_for_phone(await read_cancellog(sheets), TEST_PHONE)
    print(f"CancelLog rows for {TEST_PHONE} before test: {len(before)}")

    today = date.today()

    # Idempotent: clear any leftover bookings for the test phone first.
    stale = await cal.list_bookings_by_phone(
        TEST_PHONE, studio_datetime(today, 0), studio_datetime(today + timedelta(days=14), 23, 59)
    )
    for s in stale:
        await cal.remove_booking(s, TEST_PHONE)
    if stale:
        print(f"  cleaned up {len(stale)} leftover test bookings")

    # Three distinct weekdays (skip Sunday — no classes seeded).
    day1 = today + timedelta(days=2)  # Wed
    day2 = today + timedelta(days=4)  # Fri
    day3 = today + timedelta(days=5)  # Sat

    banner("SETUP — book three slots")
    s1 = await book_open_slot(cal, day1)
    s2 = await book_open_slot(cal, day2)
    s3 = await book_open_slot(cal, day3)
    assert s1 and s2 and s3, "could not book the three test slots"

    banner("ARRAY PATH — cancel day1 + day2 in one call")
    session = BookingSession(caller_phone=TEST_PHONE, caller_name=TEST_NAME)
    targets = [
        CancelTarget(date=s1.start.date().isoformat(), time=s1.start.strftime("%H:%M")),
        CancelTarget(date=s2.start.date().isoformat(), time=s2.start.strftime("%H:%M")),
    ]
    result = await cancel_booking(session, caller_phone=TEST_PHONE, bookings=targets)
    print(f"  result: {result}")

    banner("SINGLE PATH — cancel day3 by date+time")
    session2 = BookingSession(caller_phone=TEST_PHONE, caller_name=TEST_NAME)
    result2 = await cancel_booking(
        session2,
        caller_phone=TEST_PHONE,
        date_value=s3.start.date().isoformat(),
        time_value=s3.start.strftime("%H:%M"),
    )
    print(f"  result: {result2}")

    banner("VERIFY — calendar no longer holds the test phone")
    remaining = await cal.list_bookings_by_phone(
        TEST_PHONE,
        studio_datetime(today, 0),
        studio_datetime(today + timedelta(days=14), 23, 59),
    )
    print(f"  remaining bookings for test phone: {len(remaining)} (expect 0)")

    banner("VERIFY — CancelLog tab")
    after = cancellog_rows_for_phone(await read_cancellog(sheets), TEST_PHONE)
    new_rows = after[len(before):]
    print(f"  new CancelLog rows: {len(new_rows)} (expect 3)")
    print("  columns: timestamp | phone | name | class_type | class_date | class_time | notice_hours")
    for r in new_rows:
        print("    " + " | ".join(r))

    banner("DONE")


if __name__ == "__main__":
    asyncio.run(main())
