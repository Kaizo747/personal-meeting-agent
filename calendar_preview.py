"""Preview upcoming Google Meet events without creating or joining any bot."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


BASE_DIR = Path(__file__).resolve().parent
TOKEN_FILE = BASE_DIR / "calendar_token.json"
SCOPES = ["https://www.googleapis.com/auth/calendar.events.readonly"]
EVENT_TAG = "[AI Notes]"
DAYS_TO_PREVIEW = 14


def get_meet_link(event: dict) -> str | None:
    """Return the official video-conference link when it is a Google Meet URL."""
    direct_link = event.get("hangoutLink", "")
    if "meet.google.com" in direct_link:
        return direct_link

    for entry_point in event.get("conferenceData", {}).get("entryPoints", []):
        uri = entry_point.get("uri", "")
        if entry_point.get("entryPointType") == "video" and "meet.google.com" in uri:
            return uri
    return None


def main() -> None:
    if not TOKEN_FILE.exists():
        raise FileNotFoundError("calendar_token.json is missing. Run calendar_authorize.py first.")

    credentials = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")

    now = datetime.now(timezone.utc)
    service = build("calendar", "v3", credentials=credentials, cache_discovery=False)
    result = service.events().list(
        calendarId="primary",
        timeMin=now.isoformat(),
        timeMax=(now + timedelta(days=DAYS_TO_PREVIEW)).isoformat(),
        singleEvents=True,
        orderBy="startTime",
        maxResults=100,
    ).execute()

    events = result.get("items", [])
    meet_events = [
        event for event in events
        if event.get("status") != "cancelled" and get_meet_link(event)
    ]

    if not meet_events:
        print(f"No Google Meet events were found in the next {DAYS_TO_PREVIEW} days.")
        return

    print("Preview only — no bot will be created or scheduled.\n")
    for event in meet_events:
        title = event.get("summary") or "Untitled meeting"
        start = event.get("start", {}).get("dateTime") or event.get("start", {}).get("date", "Unknown")
        eligible = EVENT_TAG.lower() in title.lower()
        label = "ELIGIBLE" if eligible else "NOT SELECTED"
        print(f"[{label}] {start} | {title}")
        print(f"  {get_meet_link(event)}")

    print(f"\nOnly events whose title contains {EVENT_TAG} will be eligible later.")


if __name__ == "__main__":
    main()
