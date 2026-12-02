"""Voice clips saved on the robot, so it can talk a little without the PC.

The PC records each phrase with the Windows voice and copies it onto the
robot (firmware 2.2, needs a speaker). After that the robot plays them by
itself: from the Sounds buttons on its web page, and when it does a move from
the web page (a clip named after a move, e.g. "wave", is said during that
move). "boot" is said when the robot starts, "lowbattery" when it needs
charging.

The robot has room for about a minute of voice, so clips are short.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import speech
from .robot import MOVE_NAME_RE, RobotError, wav_seconds

# Space left free on the robot for its own files (learned moves, settings).
RESERVE_BYTES = 64 * 1024


@dataclass
class Clip:
    name: str
    text: str = ""
    punchline: str = ""   # for jokes: said after a little pause
    laugh: bool = False   # a giggle instead of words


# Most important first: if the robot runs out of room, the last ones are skipped.
STARTER_CLIPS = [
    Clip("boot", "Hello! I'm Sesame. Let's play!"),
    Clip("wave", "Hi there!"),
    Clip("dance", "Let's dance!"),
    Clip("bow", "Thank you, thank you!"),
    Clip("cute", "You're my best friend!"),
    Clip("shake", "Nice to meet you!"),
    Clip("worm", "Wiggle wiggle wiggle!"),
    Clip("pushup", "One, two, three. I'm so strong!"),
    Clip("swim", "Splish splash!"),
    Clip("crab", "Pinch pinch! I'm a crab!"),
    Clip("freaky", "Beep boop! Silly robot mode!"),
    Clip("point", "Look over there!"),
    Clip("shrug", "Hmm, I don't know!"),
    Clip("dead", "Oh no!", punchline="Just kidding!"),
    Clip("rest", "Time for a little nap."),
    Clip("stand", "Ready!"),
    Clip("lowbattery", "I'm getting tired. Please charge my battery!"),
    Clip("laugh", laugh=True),
    Clip("goodnight", "Good night! Sweet dreams!"),
    Clip("joke1", "Why did the robot go on holiday?", punchline="It needed to recharge its batteries!"),
    Clip("joke2", "What do you call a sleeping dinosaur?", punchline="A dino-snore!"),
    Clip("joke3", "How do you make an octopus laugh?", punchline="With ten-tickles!"),
]


def render_clip(clip: Clip, voice: str | None = None) -> bytes | None:
    """The clip as a small WAV, or None if this PC has no voice to record it."""
    if clip.laugh:
        return speech.to_clip(speech.render_laugh(voice))
    first = speech.to_clip(speech.render_speech(clip.text, voice))
    if not clip.punchline or first is None:
        return first
    second = speech.to_clip(speech.render_speech(clip.punchline, voice))
    pause = 1200 if clip.text.rstrip().endswith("?") else 500
    return speech.concat_wavs([first, speech.silence(pause), second]) if second else first


def free_bytes(info: dict) -> int | None:
    st = info.get("storage")
    if not isinstance(st, dict):
        return None
    return max(0, int(st.get("total", 0)) - int(st.get("used", 0)) - RESERVE_BYTES)


def install(robot, clips=STARTER_CLIPS, voice: str | None = None, log=print,
            render=render_clip) -> tuple[list[str], list[str]]:
    """Records the clips on this PC and saves them on the robot.
    Returns (saved names, skipped names)."""
    info = robot.sounds()
    if not info.get("speaker"):
        log("! The robot has no speaker yet (see firmware/README.md, \"Speaker\"). Clips are saved anyway.")
    existing = {c["name"]: int(c.get("bytes", 0)) for c in info.get("clips", [])}
    room = free_bytes(info)
    saved, skipped = [], []
    for clip in clips:
        data = render(clip, voice)
        if data is None:
            log(f"! Could not record '{clip.name}' (needs Windows, or espeak elsewhere).")
            skipped.append(clip.name)
            continue
        # Replacing a clip frees its old space first.
        if room is not None and len(data) > room + existing.get(clip.name, 0):
            log(f"  No room left on the robot for '{clip.name}' ({len(data) // 1024} KB).")
            skipped.append(clip.name)
            continue
        try:
            robot.upload_clip(clip.name, data)
        except RobotError as e:
            log(f"! '{clip.name}': {e}")
            skipped.append(clip.name)
            if e.code == 507:  # storage full: the rest won't fit either
                skipped += [c.name for c in clips[clips.index(clip) + 1:]]
                break
            continue
        if room is not None:
            room -= len(data) - existing.get(clip.name, 0)
        existing[clip.name] = len(data)
        saved.append(clip.name)
        log(f"  Saved '{clip.name}' ({wav_seconds(data):.1f} s)")
    return saved, skipped


def save_phrase(robot, name: str, text: str, voice: str | None = None) -> dict:
    """Records one phrase and saves it on the robot under `name`."""
    name = name.lower()
    if not MOVE_NAME_RE.match(name):
        raise RobotError("clip names are 1-24 of a-z 0-9 - _ (e.g. wave, hello, joke4)")
    data = render_clip(Clip(name, text), voice)
    if data is None:
        raise RobotError("could not record the phrase on this PC (needs Windows, or espeak elsewhere)")
    return robot.upload_clip(name, data)


def describe(info: dict) -> str:
    clips = info.get("clips", [])
    lines = []
    if clips:
        lines.append("Clips on the robot: " + ", ".join(c["name"] for c in clips))
    else:
        lines.append("No clips on the robot yet (/clips install records a starter set).")
    lines.append("Robot noises: " + ", ".join(n for n in info.get("effects", []) if n != "boot"))
    room = free_bytes(info)
    if room is not None:
        lines.append(f"Room for about {room / (2 * speech.CLIP_RATE):.0f} more seconds of voice.")
    return "\n".join(lines)
