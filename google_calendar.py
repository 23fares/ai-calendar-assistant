"""
STEP 1 of 4: talking to Google Calendar
=======================================
This file knows nothing about AI. It only:
  - logs in to your Google account (OAuth), following the official quickstart:
    https://developers.google.com/calendar/api/quickstart/python
  - wraps the Google Calendar API calls we need (list / get / create / change / delete)
  - converts dates and times to and from your calendar's time zone
  - finds conflicts and suggests free time slots

The tools in calendar_tools.py use these functions.
"""

from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
FOLDER = Path(__file__).resolve().parent
CREDENTIALS_FILE = FOLDER / "credentials.json"  # downloaded from Google Cloud Console
TOKEN_FILE = FOLDER / "token.json"              # created automatically after first login

# "calendar" = read AND write access. (If you change this, delete token.json.)
SCOPES = ["https://www.googleapis.com/auth/calendar"]
CALENDAR_ID = "primary"  # your main calendar

# Working hours used when suggesting free slots
WORKDAY_START_HOUR = 8
WORKDAY_END_HOUR = 20


# ---------------------------------------------------------------------------
# 1) Login
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)  # run only once, then reuse the same connection
def get_service():
    """Log in and return a Google Calendar API client."""
    creds = None

    # Already logged in before? Load the saved token.
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            # Token expired: refresh it silently.
            creds.refresh(Request())
        else:
            # First time: open the browser so the user can sign in.
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    f"Missing {CREDENTIALS_FILE}. Download your OAuth 'Desktop app' "
                    "client JSON from Google Cloud Console and save it there."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        # Save the token so we don't need the browser next time.
        TOKEN_FILE.write_text(creds.to_json())

    return build("calendar", "v3", credentials=creds)


# ---------------------------------------------------------------------------
# 2) Time zone helpers
#    We use the calendar's own time zone so "3pm" means 3pm where you are.
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def get_timezone_name() -> str:
    """e.g. 'Asia/Beirut', read from your Google Calendar settings."""
    calendar = get_service().calendars().get(calendarId=CALENDAR_ID).execute()
    return calendar.get("timeZone", "UTC")


def get_timezone() -> ZoneInfo:
    return ZoneInfo(get_timezone_name())


def now() -> datetime:
    """Current date and time in the user's time zone."""
    return datetime.now(get_timezone())


def parse_dt(text: str) -> datetime:
    """'2026-12-14T15:00' -> datetime in the user's time zone."""
    dt = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:  # no time zone given -> assume the user's
        dt = dt.replace(tzinfo=get_timezone())
    return dt.astimezone(get_timezone())


def parse_date(text: str) -> datetime:
    """'2026-12-14' -> midnight at the start of that day, in the user's time zone."""
    day = datetime.fromisoformat(text.strip()[:10])
    return day.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=get_timezone())


def format_event(event: dict) -> str:
    """Turn Google's big event dictionary into one short readable line for the AI.
    The [id] at the start lets the AI later update or cancel this exact event."""
    if "dateTime" in event["start"]:
        start = parse_dt(event["start"]["dateTime"])
        end = parse_dt(event["end"]["dateTime"])
        when = f"{start:%a %Y-%m-%d %H:%M} - {end:%H:%M}"
    else:
        when = f"{event['start'].get('date')} (all day)"

    line = f"- [{event['id']}] {event.get('summary', '(no title)')} | {when}"
    if event.get("location"):
        line += f" | location: {event['location']}"
    guests = [a.get("email") for a in event.get("attendees", []) if not a.get("self")]
    if guests:
        line += f" | with: {', '.join(guests)}"
    if event.get("description"):
        line += f" | notes: {event['description'][:200]}"
    return line


# ---------------------------------------------------------------------------
# 3) Google Calendar API calls
# ---------------------------------------------------------------------------
def list_events(start: datetime, end: datetime, query: Optional[str] = None) -> list:
    """All events between start and end (optionally matching a search text)."""
    params = {
        "calendarId": CALENDAR_ID,
        "timeMin": start.isoformat(),
        "timeMax": end.isoformat(),
        "singleEvents": True,  # split repeating events into separate ones
        "orderBy": "startTime",
        "maxResults": 100,
    }
    if query:
        params["q"] = query
    return get_service().events().list(**params).execute().get("items", [])


def get_event(event_id: str) -> dict:
    return get_service().events().get(calendarId=CALENDAR_ID, eventId=event_id).execute()


def create_event(body: dict, notify_guests: bool) -> dict:
    return get_service().events().insert(
        calendarId=CALENDAR_ID, body=body, sendUpdates="all" if notify_guests else "none"
    ).execute()


def change_event(event_id: str, changes: dict) -> dict:
    """'patch' = only the fields inside `changes` are modified."""
    return get_service().events().patch(
        calendarId=CALENDAR_ID, eventId=event_id, body=changes, sendUpdates="all"
    ).execute()


def delete_event(event_id: str) -> None:
    get_service().events().delete(
        calendarId=CALENDAR_ID, eventId=event_id, sendUpdates="all"
    ).execute()


# ---------------------------------------------------------------------------
# 4) Conflicts and free-slot suggestions  (our "reschedule on conflict" feature)
# ---------------------------------------------------------------------------
def makes_you_busy(event: dict, ignore_id: Optional[str] = None) -> bool:
    """Does this event block the time?
    - all-day events (holidays, birthdays) -> no
    - events marked "Free" in Google Calendar -> no
    - the event we are currently moving -> no"""
    return (
        "dateTime" in event["start"]
        and event.get("transparency") != "transparent"
        and event["id"] != ignore_id
    )


def find_conflicts(start: datetime, end: datetime, ignore_id: Optional[str] = None) -> list:
    """Events that overlap the time from start to end."""
    return [e for e in list_events(start, end) if makes_you_busy(e, ignore_id)]


def suggest_free_slots(start: datetime, end: datetime, ignore_id: Optional[str] = None, how_many: int = 3):
    """Find free slots with the SAME length, as close as possible to the requested time.

    How it works:
      1. Get every busy period from the requested day up to 7 days later.
      2. Try every half hour (08:00, 08:30, 09:00 ...) inside working hours.
      3. Keep the ones that don't overlap anything busy.
      4. Return the `how_many` closest to what the user asked for.
    """
    length = end - start
    first_day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    search_from = max(first_day, now())          # never suggest times in the past
    search_to = first_day + timedelta(days=8)

    busy = [
        (parse_dt(e["start"]["dateTime"]), parse_dt(e["end"]["dateTime"]))
        for e in list_events(search_from, search_to)
        if makes_you_busy(e, ignore_id)
    ]

    # Start at the next half hour, e.g. 09:10 -> 09:30
    candidate = search_from.replace(second=0, microsecond=0)
    candidate += timedelta(minutes=(30 - candidate.minute % 30) % 30)

    free_slots = []
    while candidate + length <= search_to:
        candidate_end = candidate + length
        inside_working_hours = (
            candidate.hour >= WORKDAY_START_HOUR
            and candidate_end.date() == candidate.date()
            and candidate_end <= candidate.replace(hour=WORKDAY_END_HOUR, minute=0)
        )
        overlaps = any(b_start < candidate_end and candidate < b_end for b_start, b_end in busy)
        if inside_working_hours and not overlaps and candidate != start:
            free_slots.append((candidate, candidate_end))
        candidate += timedelta(minutes=30)

    # closest to the requested start first, then show them in time order
    closest = sorted(free_slots, key=lambda slot: abs(slot[0] - start))[:how_many]
    return sorted(closest)


def explain_conflict(start: datetime, end: datetime, conflicts: list, ignore_id: Optional[str] = None) -> str:
    """The message the AI receives when the requested time is taken."""
    lines = [f"CONFLICT: {start:%a %Y-%m-%d %H:%M}-{end:%H:%M} overlaps with:"]
    lines += [format_event(e) for e in conflicts]

    slots = suggest_free_slots(start, end, ignore_id)
    if slots:
        lines.append("Nearest free alternatives with the same duration:")
        for number, (s, e) in enumerate(slots, start=1):
            lines.append(f"  {number}. {s:%a %Y-%m-%d %H:%M}-{e:%H:%M}")
    else:
        lines.append("No free alternatives found in working hours in the next 7 days.")

    lines.append("Nothing was saved. Ask the user to pick an alternative, "
                 "or to confirm booking anyway (force=True).")
    return "\n".join(lines)
