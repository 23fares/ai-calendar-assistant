"""
STEP 2 of 4: the tools the AI can use
=====================================
A "tool" is a normal Python function with the @tool decorator.
LangChain sends the AI each tool's NAME, DOCSTRING and ARGUMENTS, so the AI
knows what each tool does and when to call it.
-> Write the docstrings clearly: they are instructions for the AI.

Every tool returns a STRING. That text goes back to the AI, which then writes
the final answer for the user. Errors are returned as text too, so the AI
can explain them instead of the program crashing.

Tools in this file:
  book_event      create an event (offers other times if the slot is taken)
  check_meetings  is the user busy at a date/time?
  find_events     search events by text (to get the id for update/cancel)
  update_event    change an event (offers other times if the new slot is taken)
  cancel_event    delete an event
  daily_report    summary of one day: events, busy time, free slots
"""

from datetime import timedelta
from typing import Optional

from googleapiclient.errors import HttpError
from langchain_core.tools import tool

import google_calendar as gc


@tool
def book_event(
    title: str,
    start_datetime: str,
    end_datetime: str,
    description: Optional[str] = None,
    location: Optional[str] = None,
    attendee_emails: Optional[list[str]] = None,
    force: bool = False,
) -> str:
    """Book (create) a new event on the user's Google Calendar.

    If the time overlaps another event, nothing is booked: the tool returns the
    conflicting events and the nearest free alternatives. Show them to the user and
    either book a chosen alternative, or call again with force=True if the user
    wants to double-book.

    Args:
        title: Event title, e.g. "Meeting with Sara".
        start_datetime: Start in ISO format, e.g. "2026-12-14T15:00:00" (user's local time).
        end_datetime: End in ISO format, e.g. "2026-12-14T16:00:00" (user's local time).
        description: Optional notes for the event.
        location: Optional location.
        attendee_emails: Optional list of guest email addresses to invite.
        force: Book even if it overlaps other events. Only when the user confirms.
    """
    try:
        start, end = gc.parse_dt(start_datetime), gc.parse_dt(end_datetime)
        if end <= start:
            return "Error: end time must be after start time."

        # Is the time already taken? Then suggest other times instead of booking.
        conflicts = gc.find_conflicts(start, end)
        if conflicts and not force:
            return gc.explain_conflict(start, end, conflicts)

        # Build the event in the format Google expects.
        timezone = gc.get_timezone_name()
        event = {
            "summary": title,
            "start": {"dateTime": start.isoformat(), "timeZone": timezone},
            "end": {"dateTime": end.isoformat(), "timeZone": timezone},
        }
        if description:
            event["description"] = description
        if location:
            event["location"] = location
        if attendee_emails:
            event["attendees"] = [{"email": email} for email in attendee_emails]

        created = gc.create_event(event, notify_guests=bool(attendee_emails))

        message = f"Event booked:\n{gc.format_event(created)}\nLink: {created.get('htmlLink')}"
        if conflicts:
            message += "\nNote: booked anyway (user confirmed); it overlaps with:\n"
            message += "\n".join(gc.format_event(e) for e in conflicts)
        return message
    except (HttpError, ValueError) as error:
        return f"Error booking event: {error}"


@tool
def check_meetings(start_datetime: str, end_datetime: str) -> str:
    """Check whether the user has meetings/events in a time window and list them.

    To check one moment (e.g. "do I have a meeting at 3pm?") use a short window
    such as 15:00 to 15:01. To check a whole day use 00:00 to 23:59.

    Args:
        start_datetime: Window start in ISO format, e.g. "2026-12-14T15:00:00".
        end_datetime: Window end in ISO format, e.g. "2026-12-14T16:00:00".
    """
    try:
        start, end = gc.parse_dt(start_datetime), gc.parse_dt(end_datetime)
        events = gc.list_events(start, end)
        if not events:
            return f"No events between {start:%Y-%m-%d %H:%M} and {end:%Y-%m-%d %H:%M}. The user is free."
        lines = [gc.format_event(e) for e in events]
        return f"{len(events)} event(s) found:\n" + "\n".join(lines)
    except (HttpError, ValueError) as error:
        return f"Error checking calendar: {error}"


@tool
def find_events(query: str, from_date: Optional[str] = None, days: int = 30) -> str:
    """Search the user's events by text (title, description, location, attendees).
    Use this to get the event_id before updating or cancelling an event.

    Args:
        query: Text to search for, e.g. "dentist" or "Sara".
        from_date: Optional start date "YYYY-MM-DD" (defaults to today).
        days: How many days ahead to search (default 30).
    """
    try:
        start = gc.parse_date(from_date or gc.now().date().isoformat())
        events = gc.list_events(start, start + timedelta(days=days), query=query)
        if not events:
            return f"No events matching '{query}' in the {days} days from {start:%Y-%m-%d}."
        return "\n".join(gc.format_event(e) for e in events)
    except (HttpError, ValueError) as error:
        return f"Error searching events: {error}"


@tool
def update_event(
    event_id: str,
    title: Optional[str] = None,
    start_datetime: Optional[str] = None,
    end_datetime: Optional[str] = None,
    description: Optional[str] = None,
    location: Optional[str] = None,
    add_attendee_emails: Optional[list[str]] = None,
    force: bool = False,
) -> str:
    """Change an existing event. Only the fields you pass are changed.
    If only the start is changed, the event keeps its original length.
    If the new time overlaps another event, nothing is changed: the tool returns the
    conflicts and the nearest free alternatives (call again with force=True only if
    the user confirms the overlap).

    Args:
        event_id: The event id shown in square brackets by the other tools.
        title: New title.
        start_datetime: New start in ISO format, e.g. "2026-12-14T15:00:00".
        end_datetime: New end in ISO format.
        description: New notes (replaces the old ones).
        location: New location.
        add_attendee_emails: Guest emails to add (existing guests are kept).
        force: Apply a new time even if it overlaps other events. Only when the user confirms.
    """
    try:
        event = gc.get_event(event_id)
        changes = {}  # only what changes is sent to Google

        if title:
            changes["summary"] = title
        if description is not None:
            changes["description"] = description
        if location is not None:
            changes["location"] = location

        # --- moving the event to a new time ---
        if start_datetime or end_datetime:
            if "dateTime" not in event["start"]:
                return "Error: changing the time of all-day events isn't supported."
            old_start = gc.parse_dt(event["start"]["dateTime"])
            old_end = gc.parse_dt(event["end"]["dateTime"])
            new_start = gc.parse_dt(start_datetime) if start_datetime else old_start
            # no new end given -> keep the same length as before
            new_end = gc.parse_dt(end_datetime) if end_datetime else new_start + (old_end - old_start)
            if new_end <= new_start:
                return "Error: end time must be after start time."

            # ignore_id=event_id: the event must not conflict with itself
            conflicts = gc.find_conflicts(new_start, new_end, ignore_id=event_id)
            if conflicts and not force:
                return gc.explain_conflict(new_start, new_end, conflicts, ignore_id=event_id)

            timezone = gc.get_timezone_name()
            changes["start"] = {"dateTime": new_start.isoformat(), "timeZone": timezone}
            changes["end"] = {"dateTime": new_end.isoformat(), "timeZone": timezone}

        # --- adding guests (keep the existing ones) ---
        if add_attendee_emails:
            guests = event.get("attendees", [])
            already_invited = {g.get("email", "").lower() for g in guests}
            for email in add_attendee_emails:
                if email.lower() not in already_invited:
                    guests.append({"email": email})
            changes["attendees"] = guests

        if not changes:
            return "Nothing to change: no new values were given."

        updated = gc.change_event(event_id, changes)
        return f"Event updated:\n{gc.format_event(updated)}"
    except (HttpError, ValueError) as error:
        return f"Error updating event: {error}"


@tool
def cancel_event(event_id: str) -> str:
    """Cancel (delete) an event from the user's calendar by its event_id.
    Only call this after the user has confirmed which event to cancel.

    Args:
        event_id: The event id shown in square brackets by the other tools.
    """
    try:
        event = gc.get_event(event_id)  # read it first so we can say what was cancelled
        gc.delete_event(event_id)
        return f"Cancelled: {gc.format_event(event)}"
    except HttpError as error:
        return f"Error cancelling event: {error}"


@tool
def daily_report(date: str) -> str:
    """Get the data for a daily report of the user's events on a given day.

    Args:
        date: The day in "YYYY-MM-DD" format.
    """
    try:
        day_start = gc.parse_date(date)
        events = gc.list_events(day_start, day_start + timedelta(days=1))
        if not events:
            return f"No events on {day_start:%A %Y-%m-%d}."

        timed = [e for e in events if "dateTime" in e["start"]]
        all_day = [e for e in events if "date" in e["start"]]

        # Total busy time (events marked "Free" in Google Calendar don't count)
        busy_events = [e for e in timed if gc.makes_you_busy(e)]
        periods = [(gc.parse_dt(e["start"]["dateTime"]), gc.parse_dt(e["end"]["dateTime"])) for e in busy_events]
        busy_minutes = int(sum((end - start).total_seconds() for start, end in periods) // 60)

        # Free gaps between events, inside working hours
        work_start = day_start.replace(hour=gc.WORKDAY_START_HOUR)
        work_end = day_start.replace(hour=gc.WORKDAY_END_HOUR)
        gaps = []
        pointer = work_start  # walks through the day, event by event
        for start, end in periods:
            if start > pointer and pointer < work_end:
                gaps.append(f"{pointer:%H:%M}-{min(start, work_end):%H:%M}")
            pointer = max(pointer, end)
        if pointer < work_end:
            gaps.append(f"{pointer:%H:%M}-{work_end:%H:%M}")

        report = [
            f"Date: {day_start:%A %Y-%m-%d} (time zone {gc.get_timezone_name()})",
            f"Total events: {len(events)} ({len(timed)} timed, {len(all_day)} all-day)",
            f"Total scheduled time: {busy_minutes // 60}h {busy_minutes % 60}m",
            "Events:",
            *[gc.format_event(e) for e in events],
            f"Free slots ({gc.WORKDAY_START_HOUR:02d}:00-{gc.WORKDAY_END_HOUR:02d}:00): "
            + (", ".join(gaps) if gaps else "none"),
        ]
        return "\n".join(report)
    except (HttpError, ValueError) as error:
        return f"Error building report: {error}"


# The list handed to the agent in agent.py
ALL_TOOLS = [book_event, check_meetings, find_events, update_event, cancel_event, daily_report]
