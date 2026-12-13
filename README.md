# 📅 AI Calendar Assistant

![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)
![LangChain](https://img.shields.io/badge/Framework-LangChain-1C3C3C)
![Gemini](https://img.shields.io/badge/LLM-Gemini-8E75B2)
![Google Calendar](https://img.shields.io/badge/API-Google_Calendar-4285F4?logo=googlecalendar&logoColor=white)
![Gradio](https://img.shields.io/badge/UI-Gradio-F97316)

A Python project where a **LangChain tool-calling agent** manages your Google Calendar
in plain language: book, check, update and cancel events, and get a daily report,
all from a chat interface.

**The agent works on your real calendar. Cancellations always ask for confirmation first.**

## ✨ Features

- Book events with optional guests, notes and location.
- Check whether you are busy at a specific date and time.
- Update an event's title, time, notes or location, or add guests. Moving only the start keeps the original length.
- Cancel events after an explicit confirmation.
- Daily report with a timeline of events, total busy time and free slots.
- **Conflict-aware scheduling:** if a time is taken, nothing is double-booked. The agent shows what clashes and suggests the **3 nearest free slots** of the same length.
- Understands relative dates ("tomorrow", "next Monday") and uses your calendar's own time zone.
- Remembers the conversation, so follow-ups like "move it to 11" or "yes, cancel it" work.

## 🚀 Setup and run

Use **Python 3.11+**. From the project folder in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Get a key from [Google AI Studio](https://aistudio.google.com/apikey) and edit `.env`:

```dotenv
GOOGLE_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

Connect Google Calendar (based on the [official Python quickstart](https://developers.google.com/calendar/api/quickstart/python)):

1. In [Google Cloud Console](https://console.cloud.google.com/), enable the **Google Calendar API**.
2. Set up the **OAuth consent screen** and add your Gmail as a **test user**.
3. Create an **OAuth client ID** of type **Desktop app** and download the JSON.
4. Save it in the project folder as `credentials.json`.

Start the interface and open the printed local URL (usually http://127.0.0.1:7860):

```powershell
.\.venv\Scripts\python.exe app.py
```

The first run opens a browser to sign in to Google. The login is saved in `token.json`,
so later runs skip that step.

Keep `.env`, `credentials.json` and `token.json` private. They are listed in `.gitignore`.

## 🤖 How it works

**You type a message → Gemini picks a tool → the tool calls Google Calendar → Gemini writes the reply**

```text
app.py              Gradio chat sends your message and the chat history
   │
agent.py            Gemini reads the system prompt and decides which tool to call
   │
calendar_tools.py   The tool checks conflicts, then creates / reads / changes events
   │
google_calendar.py  OAuth login and Google Calendar API calls
```

The agent can call several tools in one turn. For example, to cancel an event it
first runs `find_events` to get the real event ID, asks you to confirm, then runs
`cancel_event`.

| Tool | What it does |
|---|---|
| `book_event` | Create an event. If the time is taken, suggest the 3 closest free slots |
| `check_meetings` | Check whether you are busy at a date and time |
| `find_events` | Search events by text, to get the ID for update or cancel |
| `update_event` | Change an event. Also checks the new time for conflicts |
| `cancel_event` | Delete an event after you confirm |
| `daily_report` | Events, total busy time and free slots for one day |

Free slots are searched every 30 minutes within working hours (08:00-20:00), up to
7 days ahead. All-day events and events marked "Free" in Google Calendar don't block time.

## 💬 Example prompts

- `Book a meeting with the team tomorrow at 3pm for 1 hour`
- `Do I have any meetings on Friday at 9am?`
- `Move my meeting with Ahmed to 11am`
- `Cancel my dentist appointment`
- `Give me a report of tomorrow's events`

## 📁 Project structure

Read the files in order 1 → 4 to follow the code.

```text
ai-calendar-assistant/
├── google_calendar.py  # 1. OAuth login, Calendar API calls, free-slot finder
├── calendar_tools.py   # 2. The six @tool functions the agent can call
├── agent.py            # 3. Gemini + system prompt + tools = the agent
├── app.py              # 4. Gradio chat interface (run this)
├── requirements.txt    # Dependencies
├── .env.example        # API configuration template
├── .gitignore
└── README.md
```

## ⚠️ Limitations

- Works with your primary calendar only.
- Moving all-day events to a new time isn't supported.
- In Google's testing mode, only accounts added as test users can sign in.
