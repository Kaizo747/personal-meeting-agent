"""Send a safe sample of the final summary email format to SUMMARY_RECIPIENT."""

from personal_meeting_agent import send_summary_email


send_summary_email(
    {"meeting_id": "local-email-format-test"},
    {
        "summary": "This is a local test of the automated meeting-summary email format.",
        "key_discussion_points": ["Email delivery is configured locally."],
        "decisions": ["Keep real meeting automation disabled during testing."],
        "action_items": [{"task": "Review this test email", "owner": "You", "due_date": "Not specified"}],
        "open_questions": [],
    },
)

print("Sample meeting-summary email sent.")
