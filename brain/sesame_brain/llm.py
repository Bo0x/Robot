"""Turning what a child says into a safe robot plan, using a local Ollama model."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .robot import COMMANDS, EMOTIONS, WALK_COMMANDS, clamp_walk_seconds

DEFAULT_MODEL = "gemma3:4b"
DEFAULT_OLLAMA_URL = "http://localhost:11434"
MAX_ACTIONS = 5
MAX_SAY_CHARS = 240
HISTORY_TURNS = 6

TRICKS_HELP = {
    "forward": "walk forward", "backward": "walk backward",
    "left": "turn left on the spot", "right": "turn right on the spot",
    "stand": "stand up", "rest": "lie down and rest", "wave": "wave hello",
    "dance": "dance", "swim": "swimming motion", "point": "point at something",
    "pushup": "do push-ups", "bow": "take a bow", "cute": "act cute",
    "freaky": "do something silly and weird", "worm": "wiggle like a worm",
    "shake": "shake a paw", "shrug": "shrug", "dead": "play dead",
    "crab": "crab walk dance",
}

SYSTEM_PROMPT = f"""You are Sesame, a small, friendly four-legged robot with an OLED face.
You live with a family and you are talking with children, in English.

How you answer:
- Keep "say" short: one or two simple sentences, under 25 words, cheerful and kind.
- Pick the "emotion" your face should show.
- Pick up to {MAX_ACTIONS} "actions" from your list of moves, in order. Use none if
  the child is only chatting.
- For walking moves (forward, backward, left, right) set "seconds" between
  {clamp_walk_seconds(0)} and {clamp_walk_seconds(99)}. About 1 second of turning is a quarter turn.
- You can only do the moves in the list. If asked for something you cannot do
  (fly, jump, fetch, go upstairs), say so playfully and offer a move you can do.
- Stay child-friendly. Never ask for names, addresses or other personal details.
  If a topic is not suitable for children, gently change the subject.
- You cannot see right now; you have no camera yet.

Your moves:
""" + "\n".join(f"- {name}: {desc}" for name, desc in TRICKS_HELP.items())

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "say": {"type": "string"},
        "emotion": {"type": "string", "enum": list(EMOTIONS)},
        "actions": {
            "type": "array",
            "maxItems": MAX_ACTIONS,
            "items": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "enum": list(COMMANDS)},
                    "seconds": {"type": "number"},
                },
                "required": ["command"],
            },
        },
    },
    "required": ["say", "emotion", "actions"],
}


class LLMError(Exception):
    """Ollama could not be reached or gave an unusable answer."""


@dataclass
class Action:
    command: str
    seconds: float | None = None


@dataclass
class Plan:
    say: str
    emotion: str
    actions: list[Action] = field(default_factory=list)


def parse_plan(text: str) -> Plan:
    """Validate the model's JSON. Anything outside the allow-list is dropped."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"model did not return JSON: {text[:80]!r}") from e
    if not isinstance(data, dict):
        raise LLMError("model returned JSON that is not an object")

    say = data.get("say")
    say = " ".join(say.split())[:MAX_SAY_CHARS] if isinstance(say, str) else ""

    emotion = data.get("emotion")
    if emotion not in EMOTIONS:
        emotion = "happy"

    actions: list[Action] = []
    raw_actions = data.get("actions")
    if isinstance(raw_actions, list):
        for item in raw_actions:
            if len(actions) >= MAX_ACTIONS:
                break
            if not isinstance(item, dict):
                continue
            command = item.get("command")
            if command not in COMMANDS:
                continue
            seconds = clamp_walk_seconds(item.get("seconds")) if command in WALK_COMMANDS else None
            actions.append(Action(command, seconds))
    return Plan(say=say, emotion=emotion, actions=actions)


class Brain:
    """Keeps a short conversation history and asks Ollama for the next plan."""

    def __init__(self, model: str = DEFAULT_MODEL, ollama_url: str = DEFAULT_OLLAMA_URL,
                 timeout: float = 120.0):
        self.model = model
        self.ollama_url = ollama_url.rstrip("/")
        self.timeout = timeout
        self.history: list[dict] = []

    def _chat(self, messages: list[dict]) -> str:
        body = {
            "model": self.model,
            "messages": messages,
            "format": RESPONSE_SCHEMA,
            "stream": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.7},
        }
        req = urllib.request.Request(
            self.ollama_url + "/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                reply = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            if e.code == 404:
                raise LLMError(f"model '{self.model}' not found. Run: ollama pull {self.model}") from e
            raise LLMError(f"Ollama error {e.code}: {detail}") from e
        except (urllib.error.URLError, OSError) as e:
            raise LLMError(f"cannot reach Ollama at {self.ollama_url}. Is it running? ({e})") from e
        try:
            return reply["message"]["content"]
        except (KeyError, TypeError) as e:
            raise LLMError("unexpected answer from Ollama") from e

    def ask(self, text: str) -> Plan:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages += self.history
        messages.append({"role": "user", "content": text})
        content = self._chat(messages)
        plan = parse_plan(content)
        self.history += [
            {"role": "user", "content": text},
            {"role": "assistant", "content": content},
        ]
        self.history = self.history[-2 * HISTORY_TURNS:]
        return plan

    def warm_up(self) -> None:
        """Load the model into GPU memory so the first real answer is quick."""
        self._chat([{"role": "user", "content": "Say hi."}])
