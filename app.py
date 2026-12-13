"""
STEP 4 of 4: the chat window  (run this file:  python app.py)
=============================================================
Gradio gives us a ready-made chat page. Each time the user sends a message,
Gradio calls respond(message, history) and shows what it returns.

Read the files in order to understand the project:
  1. google_calendar.py  -> login + Google Calendar API
  2. calendar_tools.py   -> the tools the AI can call
  3. agent.py            -> Gemini + prompt + tools = agent
  4. app.py              -> this chat window
"""

import gradio as gr

import google_calendar as gc
from agent import ask_agent


def respond(message, history):
    try:
        return ask_agent(message, history)
    except Exception as error:
        # Show the problem in the chat instead of crashing the app.
        return f"⚠️ Something went wrong: {type(error).__name__}: {error}"


if __name__ == "__main__":
    # Log in to Google first (opens the browser the first time).
    timezone = gc.get_timezone_name()

    chat = gr.ChatInterface(
        fn=respond,
        title="📅 Calendar Assistant",
        description=f"Book, check, update, cancel and report on your Google Calendar. (Time zone: {timezone})",
        examples=[
            "Book a meeting with the team tomorrow at 3pm for 1 hour",
            "Do I have any meetings on Monday at 10am?",
            "Move my dentist appointment to Friday at 11am",
            "Cancel my dentist appointment",
            "Give me a report of today's events",
        ],
    )
    chat.launch()
