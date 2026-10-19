"""Create a read-only Google Calendar token for this personal project.

Run only on your own computer, not in Colab or on a shared server.
This creates a separate token and does not change Gmail authorization.
"""

from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow


BASE_DIR = Path(__file__).resolve().parent
CLIENT_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "calendar_token.json"
SCOPES = ["https://www.googleapis.com/auth/calendar.events.readonly"]


def main() -> None:
    if not CLIENT_FILE.exists():
        raise FileNotFoundError(
            "credentials.json was not found. Copy your downloaded Google OAuth "
            "Desktop client JSON file into this folder and rename it credentials.json."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    credentials = flow.run_local_server(host="localhost", port=0, open_browser=True)
    TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")
    print("Calendar authorization succeeded.")
    print("Local token saved as calendar_token.json")


if __name__ == "__main__":
    main()
