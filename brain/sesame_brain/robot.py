"""Talking to the Sesame robot over its JSON API (see firmware/README.md)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

# Commands the firmware understands (firmware/sesame-firmware-main.ino, loop()).
WALK_COMMANDS = ("forward", "backward", "left", "right")
POSE_COMMANDS = (
    "stand", "rest", "wave", "dance", "swim", "point", "pushup", "bow",
    "cute", "freaky", "worm", "shake", "shrug", "dead", "crab",
)
COMMANDS = WALK_COMMANDS + POSE_COMMANDS

# Conversational faces (firmware/face-bitmaps.h). Each has a talk_<name> variant
# that is shown while the robot is "speaking".
EMOTIONS = (
    "happy", "sad", "angry", "surprised", "sleepy",
    "love", "excited", "confused", "thinking",
)

# Walking runs until "stop" is sent, so the brain decides how long to walk.
MIN_WALK_SECONDS = 0.5
MAX_WALK_SECONDS = 6.0
# Longest built-in trick is about 5 s; leave a generous margin.
POSE_TIMEOUT_SECONDS = 15.0


class RobotError(Exception):
    """The robot could not be reached or rejected a request."""


class Robot:
    """HTTP client for a real robot, e.g. Robot("http://192.168.4.1")."""

    def __init__(self, base_url: str, timeout: float = 3.0):
        if "://" not in base_url:
            base_url = "http://" + base_url
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, path: str, body: dict | None = None) -> dict:
        data = None
        headers = {}
        if body is not None:
            # Compact separators: the firmware's parser looks for `"command":"`.
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers,
                                     method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                text = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise RobotError(f"robot answered {e.code} for {path}") from e
        except (urllib.error.URLError, OSError) as e:
            raise RobotError(f"cannot reach robot at {self.base_url} ({e})") from e
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}

    def status(self) -> dict:
        return self._request("/api/status")

    def command(self, command: str) -> None:
        self._request("/api/command", {"command": command})

    def face(self, face: str) -> None:
        self._request("/api/command", {"face": face})

    def wait_until_idle(self, command: str, timeout: float = POSE_TIMEOUT_SECONDS) -> None:
        """Tricks clear currentCommand on the robot when they finish."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(0.3)
            try:
                if self.status().get("currentCommand") != command:
                    return
            except RobotError:
                pass  # the robot is busy animating; try again


class DryRunRobot:
    """Pretends to be a robot and prints what it would do. No hardware needed."""

    def __init__(self, speedup: float = 4.0):
        self.speedup = speedup
        self.log: list[tuple[str, str]] = []

    def status(self) -> dict:
        return {"currentCommand": "", "currentFace": "default", "dryRun": True}

    def command(self, command: str) -> None:
        self.log.append(("command", command))
        print(f"   [robot] {command}")

    def face(self, face: str) -> None:
        self.log.append(("face", face))
        print(f"   [robot face] {face}")

    def wait_until_idle(self, command: str, timeout: float = POSE_TIMEOUT_SECONDS) -> None:
        time.sleep(1.0 / self.speedup)


def perform(robot, command: str, seconds: float | None = None, sleep=time.sleep) -> None:
    """Run one validated action and wait for it to finish."""
    if command == "stop":
        robot.command("stop")
        return
    if command in WALK_COMMANDS:
        duration = clamp_walk_seconds(seconds)
        robot.command(command)
        if isinstance(robot, DryRunRobot):
            duration /= robot.speedup
        sleep(duration)
        robot.command("stop")
        robot.wait_until_idle(command, timeout=3.0)  # robot returns to stand
        return
    if command in POSE_COMMANDS:
        robot.command(command)
        robot.wait_until_idle(command)
        return
    raise ValueError(f"unknown command: {command}")


def clamp_walk_seconds(seconds) -> float:
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        value = 2.0
    if value != value:  # NaN
        value = 2.0
    return max(MIN_WALK_SECONDS, min(MAX_WALK_SECONDS, value))
