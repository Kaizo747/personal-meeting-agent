# Personal Meeting Agent

This is a personal-use starter project. Windows Task Scheduler can run it every five minutes. It uses Recall.ai to join an approved Google Meet meeting, Gemini to summarize its transcript, and emails the result to you.

## Safety defaults

- `LIVE_MODE=false` means the script cannot create a bot.
- The sample meeting is disabled.
- Add only meetings you host or meetings where everyone has been informed that a recording/transcription bot will join.

## Local setup on Windows

1. Copy this entire folder to a location such as `C:\\Users\\YOUR_NAME\\Documents\\personal-meeting-agent`.
2. Open PowerShell in that folder.
3. Create a virtual environment: `py -m venv .venv`
4. Activate it: `.\\.venv\\Scripts\\Activate.ps1`
5. Install packages: `pip install -r requirements.txt`
6. Copy `.env.example` to `.env`, then add your Recall and Gemini keys.
7. Either edit `meetings.json` with a test meeting link or enable optional Calendar scheduling in `.env`. Calendar scheduling only considers Google Meet event titles containing `[AI Notes]` by default.
8. Test: `python personal_meeting_agent.py`

When you are ready for a real test, set `enabled` to `true` and `LIVE_MODE=true`, start a test meeting that you host, and run the script once during its five-minute schedule window.

## Windows Task Scheduler

After the local real test works, create a task that runs every five minutes:

- Program/script: the full path to `python.exe` inside `.venv\\Scripts`
- Add arguments: the full path to `personal_meeting_agent.py`
- Start in: the project folder

Keep the laptop powered on, awake, and connected to the internet. The script creates a bot once and then, on future task runs, retrieves the completed transcript and saves a summary JSON in `summaries`.

## Important limitations

- This is not a hosted service; when your laptop is off or asleep, scheduled checks do not happen.
- The run history is a local JSON file. Do not run two copies of the task at the same time.
- Gmail and Calendar tokens remain only on this computer. Do not upload or commit them.
