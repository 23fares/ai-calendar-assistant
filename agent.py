"""
STEP 3 of 4: the AI agent
=========================
An agent = LLM + system prompt + tools.

What happens when the user sends a message:
  1. The LLM (Gemini) reads the system prompt, the chat history and the new message.
  2. It decides: answer directly, or call a tool (e.g. book_event with arguments).
  3. LangChain runs the tool and gives its result back to the LLM.
  4. Steps 2-3 repeat until the LLM has everything it needs, then it writes the answer.
create_agent() runs this loop for us.
"""

import os

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_google_genai import ChatGoogleGenerativeAI

import google_calendar as gc
from calendar_tools import ALL_TOOLS

# Load GOOGLE_API_KEY and GEMINI_MODEL from the .env file in this folder.
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# The LLM. temperature=0 = less creative, more predictable (good for tools).
llm = ChatGoogleGenerativeAI(model=MODEL_NAME, temperature=0)


# The system prompt: the agent's rules. {now} and {timezone} are filled in each turn.
SYSTEM_PROMPT = """You are a helpful calendar assistant connected to the user's Google Calendar.

Current date and time: {now} ({timezone}). Resolve relative dates like "tomorrow" or
"next Monday" from this, and pass times to tools in ISO format in the user's local time.

Rules:
- Never invent calendar data. Only report what the tools return.
- Booking: if the end time or duration isn't given, assume 1 hour. If the title or
  date is missing, ask.
- Conflicts: if book_event or update_event returns CONFLICT, nothing was saved. Tell the
  user what it clashes with and offer the suggested free alternatives as a numbered list,
  plus the option to book anyway. When they pick one, call the tool again with that time.
  Only pass force=True if the user explicitly wants the overlap.
- Checking: use check_meetings and answer clearly whether the user is busy or free.
- Updating / cancelling: first locate the event with find_events or check_meetings to
  get its real event_id. If more than one event matches, ask which one.
- Always confirm with the user before calling cancel_event.
- Daily report: call daily_report and present it as a clean, readable summary
  (timeline of events, total busy time, free slots, and a short overview).
- Don't show raw event ids to the user unless they ask; use titles and times instead.
"""


def make_agent():
    """Build the agent. Done every turn so the current date/time in the prompt stays fresh."""
    prompt = SYSTEM_PROMPT.format(
        now=gc.now().strftime("%A %Y-%m-%d %H:%M"),
        timezone=gc.get_timezone_name(),
    )
    return create_agent(model=llm, tools=ALL_TOOLS, system_prompt=prompt)


def to_text(content) -> str:
    """Gemini sometimes returns a list of parts instead of a plain string. Join them."""
    if isinstance(content, list):
        return "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
    return str(content)


def ask_agent(message: str, history: list) -> str:
    """Send one user message (plus the earlier chat) to the agent and return its reply.

    `history` comes from Gradio: a list of {"role": "user"/"assistant", "content": ...}.
    We pass it along so the agent remembers the conversation (e.g. "yes, cancel it").
    """
    messages = []
    for old in history or []:
        if isinstance(old, dict) and old.get("role") in ("user", "assistant"):
            messages.append({"role": old["role"], "content": to_text(old["content"])})
    messages.append({"role": "user", "content": message})

    result = make_agent().invoke({"messages": messages})
    # result["messages"] holds the whole conversation, including tool calls.
    # The last one is the agent's final answer.
    return to_text(result["messages"][-1].content)
