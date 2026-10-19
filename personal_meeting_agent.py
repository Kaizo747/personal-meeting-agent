"""Personal meeting assistant runner.

Run this file every five minutes with Windows Task Scheduler. It is deliberately
safe by default: LIVE_MODE=false means no meeting bot is created.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


BASE_DIR = Path(__file__).resolve().parent
MEETINGS_FILE = BASE_DIR / "meetings.json"
RUNS_FILE = BASE_DIR / "runs.json"
SUMMARIES_DIR = BASE_DIR / "summaries"
LOGS_DIR = BASE_DIR / "logs"

LOGS_DIR.mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(LOGS_DIR / "agent.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger(__name__)

load_dotenv(BASE_DIR / ".env")

RECALL_API_KEY = os.getenv("RECALL_API_KEY", "")
RECALL_REGION = os.getenv("RECALL_REGION", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
SUMMARY_RECIPIENT = os.getenv("SUMMARY_RECIPIENT", "")
LIVE_MODE = os.getenv("LIVE_MODE", "false").lower() == "true"
GMAIL_TOKEN_FILE = BASE_DIR / "gmail_token.json"
GMAIL_SCOPE = ["https://www.googleapis.com/auth/gmail.send"]
CALENDAR_SYNC_ENABLED = os.getenv("CALENDAR_SYNC_ENABLED", "false").lower() == "true"
CALENDAR_EVENT_TAG = os.getenv("CALENDAR_EVENT_TAG", "[AI Notes]")
CALENDAR_LOOKAHEAD_MINUTES = int(os.getenv("CALENDAR_LOOKAHEAD_MINUTES", "5"))
CALENDAR_TOKEN_FILE = BASE_DIR / "calendar_token.json"
CALENDAR_SCOPE = ["https://www.googleapis.com/auth/calendar.events.readonly"]


def load_json(path: Path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(path: Path, data) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
    temporary.replace(path)


def validate_configuration() -> None:
    if not MEETINGS_FILE.exists() and not CALENDAR_SYNC_ENABLED:
        raise FileNotFoundError("meetings.json is missing.")
    if LIVE_MODE and (not RECALL_API_KEY or not RECALL_REGION or not GEMINI_API_KEY or not SUMMARY_RECIPIENT):
        raise ValueError("LIVE_MODE=true requires Recall, Gemini, and SUMMARY_RECIPIENT values in .env.")
    if LIVE_MODE and not GMAIL_TOKEN_FILE.exists():
        raise FileNotFoundError("gmail_token.json is missing. Run gmail_authorize.py first.")
    if CALENDAR_SYNC_ENABLED and not CALENDAR_TOKEN_FILE.exists():
        raise FileNotFoundError("calendar_token.json is missing. Run calendar_authorize.py first.")


def is_due(meeting: dict, now: datetime, window_minutes: int = 5) -> bool:
    if not meeting.get("enabled", False):
        return False

    if meeting.get("scheduled_at"):
        scheduled = datetime.fromisoformat(meeting["scheduled_at"].replace("Z", "+00:00"))
        minutes_since = (now - scheduled).total_seconds() / 60
        return 0 <= minutes_since <= window_minutes

    meeting_time = now.astimezone(ZoneInfo(meeting["timezone"]))
    if meeting_time.weekday() != meeting["weekday"]:
        return False

    hour, minute = map(int, meeting["start_time"].split(":"))
    scheduled = meeting_time.replace(hour=hour, minute=minute, second=0, microsecond=0)
    minutes_since = (meeting_time - scheduled).total_seconds() / 60
    return 0 <= minutes_since <= window_minutes


def run_key(meeting: dict, now: datetime) -> str:
    if meeting.get("scheduled_at"):
        return f"{meeting['id']}:{meeting['scheduled_at']}"
    local_now = now.astimezone(ZoneInfo(meeting["timezone"]))
    return f"{meeting['id']}:{local_now.date().isoformat()}:{meeting['start_time']}"


def get_meet_link(event: dict) -> str | None:
    direct_link = event.get("hangoutLink", "")
    if "meet.google.com" in direct_link:
        return direct_link
    for entry_point in event.get("conferenceData", {}).get("entryPoints", []):
        uri = entry_point.get("uri", "")
        if entry_point.get("entryPointType") == "video" and "meet.google.com" in uri:
            return uri
    return None


def get_calendar_meetings(now: datetime) -> list[dict]:
    """Return tagged Meet events currently in the scheduler's join window."""
    credentials = Credentials.from_authorized_user_file(str(CALENDAR_TOKEN_FILE), CALENDAR_SCOPE)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        CALENDAR_TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")

    service = build("calendar", "v3", credentials=credentials, cache_discovery=False)
    result = service.events().list(
        calendarId="primary",
        timeMin=(now - timedelta(minutes=CALENDAR_LOOKAHEAD_MINUTES)).isoformat(),
        timeMax=(now + timedelta(minutes=CALENDAR_LOOKAHEAD_MINUTES)).isoformat(),
        singleEvents=True,
        orderBy="startTime",
        maxResults=50,
    ).execute()

    meetings = []
    for event in result.get("items", []):
        title = event.get("summary") or "Untitled meeting"
        start = event.get("start", {}).get("dateTime")
        meeting_url = get_meet_link(event)
        if (event.get("status") == "cancelled" or not start or not meeting_url
                or CALENDAR_EVENT_TAG.lower() not in title.lower()):
            continue
        meetings.append({
            "id": f"calendar-{event['id']}",
            "title": title,
            "meeting_url": meeting_url,
            "scheduled_at": start,
            "enabled": True,
        })
    return meetings


def create_bot(meeting: dict) -> dict:
    response = requests.post(
        f"https://{RECALL_REGION}.recall.ai/api/v1/bot/",
        headers={"Authorization": f"Token {RECALL_API_KEY}", "Content-Type": "application/json"},
        json={
            "meeting_url": meeting["meeting_url"],
            "bot_name": "Meeting Notes Assistant",
            "metadata": {"meeting_id": meeting["id"], "meeting_title": meeting["title"]},
            "recording_config": {"transcript": {"provider": {"recallai_streaming": {}}}},
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def get_bot(bot_id: str) -> dict:
    response = requests.get(
        f"https://{RECALL_REGION}.recall.ai/api/v1/bot/{bot_id}/",
        headers={"Authorization": f"Token {RECALL_API_KEY}", "Accept": "application/json"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def readable_transcript(data: list[dict]) -> str:
    lines = []
    for entry in data:
        participant = entry.get("participant") or {}
        speaker = participant.get("name") or entry.get("speaker") or "Unknown speaker"
        words = entry.get("words") or []
        text = " ".join(word.get("text") or word.get("word") or "" for word in words).strip()
        if text:
            lines.append(f"{speaker}: {text}")
    return "\n".join(lines)


def summarize(transcript: str) -> dict:
    client = genai.Client(api_key=GEMINI_API_KEY, http_options={"timeout": 60_000})
    prompt = f'''Create a factual meeting summary from the transcript below.
Do not invent facts, decisions, owners, or dates. Use "Not specified" when absent.
Return only valid JSON with these keys: summary, key_discussion_points, decisions,
action_items (each with task, owner, due_date), and open_questions.

TRANSCRIPT:
{transcript}'''
    response = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        generation_config={"max_output_tokens": 1200, "thinking_level": "low"},
    )
    text = response.output_text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    return json.loads(text)


def send_summary_email(run: dict, summary: dict) -> None:
    credentials = Credentials.from_authorized_user_file(str(GMAIL_TOKEN_FILE), GMAIL_SCOPE)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        GMAIL_TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")

    def bullets(items) -> str:
        return "\n".join(f"- {item}" for item in items) if items else "- None"

    actions = summary.get("action_items", [])
    action_text = "\n".join(
        f"- Task: {item.get('task', 'Not specified')}\n"
        f"  Owner: {item.get('owner', 'Not specified')}\n"
        f"  Due date: {item.get('due_date', 'Not specified')}"
        for item in actions
    ) or "- None"

    message = EmailMessage()
    message["To"] = SUMMARY_RECIPIENT
    message["Subject"] = f"Meeting summary - {run['meeting_id']}"
    message.set_content(
        f"""Hello,

Here is your automated meeting summary.

SUMMARY
{summary.get('summary', 'Not specified')}

KEY DISCUSSION POINTS
{bullets(summary.get('key_discussion_points', []))}

DECISIONS
{bullets(summary.get('decisions', []))}

ACTION ITEMS
{action_text}

OPEN QUESTIONS
{bullets(summary.get('open_questions', []))}
"""
    )
    encoded = base64.urlsafe_b64encode(message.as_bytes()).decode()
    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    service.users().messages().send(userId="me", body={"raw": encoded}).execute()


def process_completed_runs(runs: dict) -> None:
    for key, run in runs.items():
        if run["state"] != "bot_created":
            continue
        bot = get_bot(run["bot_id"])
        changes = bot.get("status_changes", [])
        latest = changes[-1] if changes else {}
        status = latest.get("code", "unknown")
        log.info("%s: bot status is %s", key, status)
        if status == "fatal":
            run["state"] = "failed"
            run["error"] = latest.get("message", "Recall bot failed")
            continue
        if status != "done":
            continue
        recordings = bot.get("recordings", [])
        download_url = (recordings[0].get("media_shortcuts", {}).get("transcript", {})
                        .get("data", {}).get("download_url")) if recordings else None
        if not download_url:
            log.info("%s: transcript is not ready yet", key)
            continue
        transcript_response = requests.get(download_url, timeout=30)
        transcript_response.raise_for_status()
        transcript = readable_transcript(transcript_response.json())
        if not transcript:
            run["state"] = "failed"
            run["error"] = "Transcript was empty"
            continue
        summary = summarize(transcript)
        SUMMARIES_DIR.mkdir(exist_ok=True)
        filename = SUMMARIES_DIR / f"{key.replace(':', '_')}.json"
        save_json(filename, {"run": run, "summary": summary})
        send_summary_email(run, summary)
        run["state"] = "email_sent"
        run["summary_file"] = str(filename.name)
        log.info("%s: summary saved and email sent", key)


def main() -> None:
    validate_configuration()
    now = datetime.now(timezone.utc)
    log.info("Agent started | LIVE_MODE=%s | CALENDAR_SYNC_ENABLED=%s", LIVE_MODE, CALENDAR_SYNC_ENABLED)
    meetings = load_json(MEETINGS_FILE, []) if MEETINGS_FILE.exists() else []
    if CALENDAR_SYNC_ENABLED:
        calendar_meetings = get_calendar_meetings(now)
        meetings.extend(calendar_meetings)
        log.info("Calendar sync found %d tagged Meet event(s) in the join window", len(calendar_meetings))
    runs = load_json(RUNS_FILE, {})

    try:
        if LIVE_MODE:
            for meeting in meetings:
                key = run_key(meeting, now)
                if is_due(meeting, now) and key not in runs:
                    log.info("Creating bot for: %s", meeting["title"])
                    bot = create_bot(meeting)
                    runs[key] = {"state": "bot_created", "bot_id": bot["id"], "meeting_id": meeting["id"], "created_at": now.isoformat()}
        else:
            for meeting in meetings:
                if is_due(meeting, now):
                    log.info("TEST MODE: Would create a bot for: %s", meeting["title"])

        if LIVE_MODE:
            process_completed_runs(runs)
    except Exception:
        log.exception("Agent run failed")
    finally:
        save_json(RUNS_FILE, runs)


if __name__ == "__main__":
    main()
