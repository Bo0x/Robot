"""Talking to the Sesame robot over its JSON API (see firmware/README.md)."""

from __future__ import annotations

import io
import json
import re
import socket
import time
import uuid
import wave
import urllib.error
import urllib.parse
import urllib.request

# Walking: (speed, turn) for /api/walk. turn > 0 is left.
WALK_DIRECTIONS = {
    "forward": (1.0, 0.0),
    "backward": (-1.0, 0.0),
    "left": (0.0, 1.0),
    "right": (0.0, -1.0),
}
WALK_COMMANDS = tuple(WALK_DIRECTIONS)
# Built-in tricks (firmware/movement-sequences.h).
POSE_COMMANDS = (
    "stand", "rest", "wave", "dance", "swim", "point", "pushup", "bow",
    "cute", "freaky", "worm", "shake", "shrug", "dead", "crab",
)
COMMANDS = WALK_COMMANDS + POSE_COMMANDS
# Names a custom move can't use (firmware isReservedMoveName + the brain's own actions).
RESERVED_NAMES = set(COMMANDS) | {"stop", "walk", "puppet", "copy_me", "invent_move"}

# Conversational faces (firmware/face-bitmaps.h). Each has a talk_<name> variant
# that is shown while the robot is "speaking".
EMOTIONS = (
    "happy", "sad", "angry", "surprised", "sleepy",
    "love", "excited", "confused", "thinking",
)

JOINTS = ("R1", "R2", "L1", "L2", "R4", "R3", "L3", "L4")
MOVE_NAME_RE = re.compile(r"^[a-z0-9_-]{1,24}$")

# Walking runs until "stop" is sent (or the robot's own timer ends it).
MIN_WALK_SECONDS = 0.5
MAX_WALK_SECONDS = 6.0
# Longest built-in trick is about 5 s; custom moves can be longer.
POSE_TIMEOUT_SECONDS = 15.0
CUSTOM_TIMEOUT_SECONDS = 45.0


class RobotError(Exception):
    """The robot could not be reached or rejected a request."""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


class Robot:
    """HTTP client for a real robot, e.g. Robot("http://192.168.4.1")."""

    def __init__(self, base_url: str, timeout: float = 3.0):
        if "://" not in base_url:
            base_url = "http://" + base_url
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.has_walk_api = True  # False on firmware older than 2.0
        self.poll_interval = 0.3

    def _request(self, path: str, body: dict | None = None, *, raw: bytes | None = None,
                 content_type: str = "", timeout: float | None = None) -> dict:
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
        elif raw is not None:
            data = raw
            headers["Content-Type"] = content_type
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers,
                                     method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                text = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = json.loads(e.read().decode("utf-8", "replace")).get("error", "")
            except (ValueError, AttributeError, OSError):
                pass
            msg = f"robot answered {e.code} for {path}" + (f": {detail}" if detail else "")
            raise RobotError(msg, e.code) from e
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

    def walk(self, speed: float, turn: float, seconds: float) -> None:
        """Walk; the robot stops by itself after `seconds` (firmware 2.0)."""
        ms = int(max(0.0, min(60.0, seconds)) * 1000)
        self._request("/api/walk", {"speed": round(speed, 3), "turn": round(turn, 3), "ms": ms})

    def joints(self, angles: dict, speed: float | None = None, face: str | None = None) -> None:
        body = {k: int(round(v)) for k, v in angles.items() if k in JOINTS}
        if speed is not None:
            body["speed"] = int(max(0, min(1000, speed)))
        if face:
            body["face"] = face
        self._request("/api/joints", body)

    def moves(self) -> dict:
        """{"builtin": [...], "custom": [...], "descriptions": {name: text}, ...}"""
        try:
            info = self._request("/api/moves")
        except RobotError as e:
            if e.code == 404:  # firmware before 2.0
                return {"builtin": list(POSE_COMMANDS), "custom": [], "descriptions": {}}
            raise
        info.setdefault("custom", [])
        info.setdefault("descriptions", {})
        return info

    def add_move(self, move: dict, save: bool = True) -> None:
        self._request("/api/moves" + ("" if save else "?save=0"), move)

    def delete_move(self, name: str) -> None:
        self._request("/api/moves/delete", {"name": name})

    def is_busy(self, command: str) -> bool:
        st = self.status()
        if "busy" in st:  # firmware 2.0
            return bool(st["busy"])
        return st.get("currentCommand") == command

    def wait_until_idle(self, command: str, timeout: float = POSE_TIMEOUT_SECONDS) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            try:
                if not self.is_busy(command):
                    return
            except RobotError:
                pass  # busy animating; try again


    # -- Speaker (firmware 2.1 + a speaker wired in) ----------------------------

    def speaker_info(self) -> dict | None:
        """{"speaker": true, "playing": ..., "volume": ..., "port": 8081} or None."""
        try:
            audio = self.status().get("audio")
        except RobotError:
            return None
        return audio if isinstance(audio, dict) and audio.get("speaker") else None

    def play_wav(self, data: bytes, stop_event=None) -> None:
        """Play a WAV file on the robot and wait until it has finished.

        The sound is streamed to the robot's audio port, which plays it as it
        arrives (so sending takes about as long as the sound itself)."""
        info = self.speaker_info() or {}
        port = int(info.get("port", 8081))
        host = urllib.parse.urlsplit(self.base_url).hostname
        seconds = wav_seconds(data)
        start = time.monotonic()
        try:
            with socket.create_connection((host, port), timeout=5) as sock:
                for i in range(0, len(data), 4096):
                    if stop_event is not None and stop_event.is_set():
                        break
                    sock.sendall(data[i:i + 4096])
                try:
                    sock.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
        except OSError as e:
            raise RobotError(f"cannot send sound to the robot ({e})") from e
        # The robot still has a little sound buffered: wait for it to finish.
        deadline = start + seconds + 3.0
        while time.monotonic() < deadline:
            if stop_event is not None and stop_event.is_set():
                self.audio_stop()
                return
            remaining = start + seconds - time.monotonic()
            if remaining > 0.4:
                time.sleep(min(remaining - 0.3, 0.5))
                continue
            try:
                audio = self.status().get("audio") or {}
            except RobotError:
                return
            if not audio.get("playing"):
                return
            time.sleep(0.1)

    def audio_stop(self) -> None:
        try:
            self._request("/api/audio/stop", {})
        except RobotError:
            pass

    def tone(self, notes) -> None:
        """notes: (Hz, ms) or (Hz, ms, slide to Hz) tuples."""
        self._request("/api/audio/tone", {"notes": [[int(x) for x in n] for n in notes]})

    def set_volume(self, volume: int) -> None:
        self._request(f"/setSettings?volume={max(0, min(100, int(volume)))}")

    # -- Sounds kept on the robot (firmware 2.2): they play without the PC --

    def sounds(self) -> dict:
        """{"speaker", "effects": [...], "clips": [{"name", "bytes"}], "storage": {"used", "total"}}.
        Raises RobotError (404) on firmware before 2.2."""
        return self._request("/api/sounds")

    def play_sound(self, name: str) -> None:
        """A saved clip, or else a robot noise ("happy", "giggle"...)."""
        self._request("/api/sound", {"name": name})

    def upload_clip(self, name: str, data: bytes) -> dict:
        """Save a WAV file on the robot as /sounds/<name>.wav."""
        if not MOVE_NAME_RE.match(name):
            raise RobotError("clip names are 1-24 of a-z 0-9 - _")
        boundary = "sesame" + uuid.uuid4().hex
        body = (f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{name}.wav"\r\n'
                "Content-Type: audio/wav\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
        # Writing to the robot's flash is slow: allow about 10 s per 100 KB.
        return self._request(f"/api/sounds/upload?name={name}", raw=body,
                             content_type=f"multipart/form-data; boundary={boundary}",
                             timeout=15 + len(data) / 10_000)

    def delete_clip(self, name: str) -> None:
        self._request("/api/sounds/delete", {"name": name})


def wav_seconds(data: bytes) -> float:
    try:
        with wave.open(io.BytesIO(data)) as w:
            return w.getnframes() / float(w.getframerate())
    except (wave.Error, EOFError):
        return 0.0


class DryRunRobot:
    """Pretends to be a robot and prints what it would do. No hardware needed."""

    has_walk_api = True

    def __init__(self, speedup: float = 4.0, quiet_joints: bool = True):
        self.speedup = speedup
        self.quiet_joints = quiet_joints
        self.log: list[tuple] = []
        self.custom: dict[str, dict] = {}

    def status(self) -> dict:
        return {"currentCommand": "", "busy": False, "currentFace": "default", "dryRun": True}

    def command(self, command: str) -> None:
        if command not in COMMANDS and command != "stop" and command not in self.custom:
            raise RobotError("robot answered 400 for /api/command: Unknown command", 400)
        self.log.append(("command", command))
        print(f"   [robot] {command}")

    def face(self, face: str) -> None:
        self.log.append(("face", face))
        print(f"   [robot face] {face}")

    def walk(self, speed: float, turn: float, seconds: float) -> None:
        self.log.append(("walk", speed, turn, seconds))
        print(f"   [robot] walk speed={speed:g} turn={turn:g} for {seconds:g}s")

    def joints(self, angles: dict, speed: float | None = None, face: str | None = None) -> None:
        self.log.append(("joints", dict(angles), speed, face))
        if not self.quiet_joints:
            print("   [robot joints] " + " ".join(f"{k}={int(v)}" for k, v in angles.items()))

    def moves(self) -> dict:
        return {
            "builtin": list(POSE_COMMANDS),
            "custom": list(self.custom),
            "descriptions": {n: m.get("description", "") for n, m in self.custom.items()
                             if m.get("description")},
        }

    def add_move(self, move: dict, save: bool = True) -> None:
        if len(self.custom) >= 16 and move["name"] not in self.custom:
            raise RobotError("robot answered 400 for /api/moves: too many custom moves (max 16)", 400)
        self.custom[move["name"]] = move
        self.log.append(("add_move", move["name"]))
        print(f"   [robot] learned move '{move['name']}'")

    def delete_move(self, name: str) -> None:
        if self.custom.pop(name, None) is None:
            raise RobotError("robot answered 404 for /api/moves/delete: no custom move with that name", 404)
        self.log.append(("delete_move", name))

    def is_busy(self, command: str) -> bool:
        return False

    speaker = False  # set True to pretend a speaker is wired in

    def speaker_info(self) -> dict | None:
        return {"speaker": True, "playing": False, "volume": 60, "port": 8081} if self.speaker else None

    def play_wav(self, data: bytes, stop_event=None) -> None:
        seconds = wav_seconds(data)
        self.log.append(("play_wav", round(seconds, 2)))
        print(f"   [robot speaker] {seconds:.1f} s of sound")
        time.sleep(seconds / self.speedup)

    def audio_stop(self) -> None:
        self.log.append(("audio_stop",))

    def tone(self, notes) -> None:
        self.log.append(("tone", list(notes)))

    def set_volume(self, volume: int) -> None:
        self.log.append(("volume", volume))

    clips: dict[str, int] = {}
    storage_total = 1_400_000

    def sounds(self) -> dict:
        used = 40_000 + sum(self.clips.values())
        return {"speaker": self.speaker, "effects": ["hello", "happy", "giggle"],
                "clips": [{"name": n, "bytes": b} for n, b in self.clips.items()],
                "storage": {"used": used, "total": self.storage_total}}

    def play_sound(self, name: str) -> None:
        self.log.append(("play_sound", name))

    def upload_clip(self, name: str, data: bytes) -> dict:
        self.clips = dict(self.clips)
        self.clips[name] = len(data)
        self.log.append(("upload_clip", name, len(data)))
        return {"status": "ok", "name": name, "bytes": len(data), "seconds": round(wav_seconds(data), 1)}

    def delete_clip(self, name: str) -> None:
        if name not in self.clips:
            raise RobotError("robot answered 404 for /api/sounds/delete: no clip with that name", 404)
        self.clips = dict(self.clips)
        del self.clips[name]
        self.log.append(("delete_clip", name))

    def wait_until_idle(self, command: str, timeout: float = POSE_TIMEOUT_SECONDS) -> None:
        time.sleep(1.0 / self.speedup)


def perform(robot, command: str, seconds: float | None = None, sleep=time.sleep) -> None:
    """Run one move (walk, trick or custom move) and wait for it to finish."""
    if command == "stop":
        robot.command("stop")
        return
    if command in WALK_DIRECTIONS:
        duration = clamp_walk_seconds(seconds)
        wait = duration / robot.speedup if isinstance(robot, DryRunRobot) else duration
        speed, turn = WALK_DIRECTIONS[command]
        if robot.has_walk_api:
            try:
                # The robot stops by itself, even if this PC loses Wi-Fi.
                robot.walk(speed, turn, duration)
                sleep(wait)
                robot.wait_until_idle(command, timeout=3.0)
                return
            except RobotError as e:
                if e.code != 404:
                    raise
                robot.has_walk_api = False  # old firmware: walk the old way
        robot.command(command)
        sleep(wait)
        robot.command("stop")
        robot.wait_until_idle(command, timeout=3.0)  # robot returns to stand
        return
    if not MOVE_NAME_RE.match(command):
        raise ValueError(f"unknown command: {command}")
    robot.command(command)  # the robot rejects names it doesn't know (RobotError)
    timeout = POSE_TIMEOUT_SECONDS if command in POSE_COMMANDS else CUSTOM_TIMEOUT_SECONDS
    robot.wait_until_idle(command, timeout=timeout)


def clamp_walk_seconds(seconds) -> float:
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        value = 2.0
    if value != value:  # NaN
        value = 2.0
    return max(MIN_WALK_SECONDS, min(MAX_WALK_SECONDS, value))
