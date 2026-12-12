"""
The last part of the conversation, to bring along to another Gemini key or model.

Google can resume a session itself, but only for the key and the model it was
opened with. When the first key runs out, the new session starts empty: it would
not know what "va kattasi-chi?" refers to, and the question that met the limit
would stay unanswered. So the last exchanges are kept here as text and told to the
new session.

A tool may already have done its work when the limit came (goods were put on the
receipt, the answer was not spoken). Asking again would put them on it twice, so
what the tools answered to the open question is kept too, and the new session is
told to speak from that instead of calling them again.

In memory only: customers' talk is not for keeping.
"""
from __future__ import annotations

import time
from collections import deque

from core import outcome

KEEP = 16               # exchanges count twice: question and answer
MAX_CHARS = 600         # of one entry
FRESH = 45.0            # seconds an unanswered question still wants its answer


class Carry:
    def __init__(self):
        self._said: deque[tuple[str, str]] = deque(maxlen=KEEP)    # ("user"|"model", text)
        self._tools: list[str] = []        # answered since the last thing the model said
        self._asked = 0.0                  # when the open question was asked; 0 = none

    def user(self, text: str, typed: bool = False) -> None:
        """Speech is noted when its turn ends, after its tools ran; typed text
        before them, so tools noted until then belong to something older."""
        if typed:
            self._tools = []
        text = " ".join(str(text or "").split())[:MAX_CHARS]
        if text:
            self._said.append(("user", text))
            self._asked = time.monotonic()

    def tool(self, name: str, answer) -> None:
        answer = str(answer)
        if "<<<UNTRUSTED" in answer:
            # Text from the internet. Shortened inside its markers, never across
            # them: without the closing one, what follows would look like it too.
            answer = outcome.untrusted("web", outcome.unwrap(answer)[:MAX_CHARS])
        else:
            answer = answer[:MAX_CHARS]
        self._tools = self._tools[-4:] + [f"{name}: {answer}"]

    def model(self, text: str) -> None:
        text = " ".join(str(text or "").split())[:MAX_CHARS]
        if text:
            self._said.append(("model", text))
            self.settle()

    def settle(self) -> None:
        """Nothing is waiting for an answer any more."""
        self._asked, self._tools = 0.0, []

    def clear(self) -> None:
        self._said.clear()
        self.settle()

    def turns(self, now: str = "") -> tuple[list[dict], bool]:
        """What to send to a new session, and whether it should speak at once.
        `now` describes what is open on the screen (the receipt)."""
        said = list(self._said)
        waiting = bool(self._asked) and time.monotonic() - self._asked < FRESH
        if not said and not now:
            return [], False
        note = ["[CONTINUED] The connection was replaced in the middle of this conversation. "
                "What was said before is above. Never mention the connection."]
        if now:
            note.append(now)
        if not waiting:
            note.append("Nothing is waiting for an answer: say nothing until you are spoken to.")
        elif self._tools:
            note.append("The last message has no spoken answer yet, but its tools HAVE ALREADY RUN. "
                        "Do not call them again for it. Answer from what they returned, below.")
        else:
            note.append("The last message has no answer yet. Answer it now.")
        turns = [{"role": who, "parts": [{"text": text}]} for who, text in said]
        # What the tools returned stands apart from the instructions.
        turns.append({"role": "user", "parts": [{"text": t} for t in
                      ["\n".join(note)] + (self._tools if waiting else [])]})
        return turns, waiting
