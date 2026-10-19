"""Send one test email using the local Gmail authorization token."""

import base64
from email.message import EmailMessage
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


BASE_DIR = Path(__file__).resolve().parent
TOKEN_FILE = BASE_DIR / "gmail_token.json"
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


def main() -> None:
    if not TOKEN_FILE.exists():
        raise FileNotFoundError("gmail_token.json is missing. Run gmail_authorize.py first.")

    credentials = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")

    recipient = input("Enter your own Gmail address for the test: ").strip()
    if "@" not in recipient:
        raise ValueError("Enter a valid email address.")

    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = "TEST - Personal Meeting Agent"
    message.set_content(
        "This is a test email from your Personal Meeting Agent. "
        "No meeting content is included."
    )

    encoded = base64.urlsafe_b64encode(message.as_bytes()).decode()
    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    result = service.users().messages().send(userId="me", body={"raw": encoded}).execute()
    print("Test email sent successfully.")
    print("Gmail message ID:", result["id"])


if __name__ == "__main__":
    main()
