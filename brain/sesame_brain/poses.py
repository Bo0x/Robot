"""Poses Sesame can combine into new moves, and turning them into custom moves.

Every pose here is taken from one of the robot's built-in tricks
(firmware/movement-sequences.h), so it is known to be balanced and safe.
The AI picks poses and timings; this module builds the move JSON the robot
stores (POST /api/moves, see firmware/README.md "Custom moves").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .robot import EMOTIONS, JOINTS, RESERVED_NAMES

# Joint order: R1 R2 L1 L2 R4 R3 L3 L4 (front hips, back hips, back feet, front feet).
_STAND = (135, 45, 45, 135, 0, 180, 0, 180)

POSES: dict[str, tuple[tuple[int, ...], str]] = {
    "stand": (_STAND, "standing tall on four legs"),
    "lie_down": ((90, 90, 90, 90, 90, 90, 90, 90), "lying flat on the belly"),
    "belly_flop": ((135, 45, 45, 135, 90, 90, 90, 90), "legs spread out, belly down"),
    "bow": ((180, 0, 0, 180, 0, 90, 90, 180), "front low, bottom up, like a bow"),
    "sit_up": ((180, 20, 0, 160, 180, 0, 180, 0), "sitting up on the back legs, front paws up"),
    "sit_kick_a": ((180, 20, 0, 160, 180, 0, 180, 45), "sitting, one back foot kicks"),
    "sit_kick_b": ((180, 20, 0, 160, 135, 0, 180, 0), "sitting, the other back foot kicks"),
    "paw_up": ((100, 45, 45, 90, 80, 180, 180, 180), "standing on three legs, one front paw high"),
    "paw_half": ((100, 45, 45, 90, 80, 180, 100, 180), "standing on three legs, front paw half up"),
    "point": ((135, 100, 25, 90, 80, 170, 145, 180), "pointing forward with one front leg"),
    "pushup_up": ((180, 45, 0, 135, 0, 90, 90, 180), "push-up, arms straight"),
    "pushup_down": ((180, 45, 0, 135, 0, 180, 0, 180), "push-up, chest down"),
    "dance_a": ((90, 90, 90, 90, 115, 115, 10, 10), "dance pose, feet one way"),
    "dance_b": ((90, 90, 90, 90, 160, 160, 65, 65), "dance pose, feet the other way"),
    "swim": ((135, 45, 45, 135, 90, 90, 90, 90), "paddling like swimming"),
    "worm_a": ((180, 0, 0, 180, 45, 45, 135, 135), "stretched long, wiggle one way"),
    "worm_b": ((180, 0, 0, 180, 135, 135, 45, 45), "stretched long, wiggle the other way"),
    "shake_a": ((135, 90, 45, 90, 45, 90, 90, 135), "shaking, feet in"),
    "shake_b": ((135, 90, 45, 90, 0, 90, 90, 180), "shaking, feet out"),
    "crab_a": ((90, 90, 90, 90, 45, 135, 0, 180), "crab, legs one way"),
    "crab_b": ((90, 90, 90, 90, 0, 180, 45, 135), "crab, legs the other way"),
    "shrug": ((135, 45, 45, 135, 180, 0, 180, 0), "feet tucked up, shrugging"),
    "freaky_a": ((180, 0, 0, 180, 90, 0, 0, 180), "weird stretch"),
    "freaky_b": ((180, 0, 0, 180, 90, 25, 0, 180), "weird stretch with a twitch"),
}

MIN_STEPS, MAX_STEPS = 1, 10
MIN_MS, MAX_MS = 150, 2000
MAX_REPEAT = 6
MAX_TOTAL_MS = 30_000
MAX_DESCRIPTION = 120


class MoveError(ValueError):
    """The AI's move design can't be used."""


@dataclass
class MoveDesign:
    name: str
    description: str
    emotion: str
    repeat: int
    steps: list[tuple[str, int]] = field(default_factory=list)  # (pose, ms)

    def duration_ms(self) -> int:
        return self.repeat * sum(ms for _, ms in self.steps)

    def to_robot_json(self) -> dict:
        """Custom move for POST /api/moves."""
        steps = [dict(pose_angles(pose), wait=ms) for pose, ms in self.steps]
        body = steps if self.repeat == 1 else [{"repeat": self.repeat, "steps": steps}]
        return {
            "name": self.name,
            "description": self.description,
            "face": self.emotion,
            "end": "stand",
            "steps": body,
        }


def pose_angles(pose: str) -> dict[str, int]:
    return dict(zip(JOINTS, POSES[pose][0]))


def clean_name(raw, existing_builtin=()) -> str:
    """Turn 'Happy Hop!' into 'happy_hop'. Built-in names get a suffix."""
    name = str(raw or "").strip().lower()
    name = re.sub(r"[\s]+", "_", name)
    name = re.sub(r"[^a-z0-9_-]", "", name).strip("_-")[:24].strip("_-")
    if not name:
        name = "my_move"
    if name in RESERVED_NAMES or name in existing_builtin:
        name = (name[:21] + "_my").strip("_")
    return name


def design_from_json(data, existing_builtin=()) -> MoveDesign:
    """Validate the AI's design (the design schema in llm.py) and clamp it."""
    if not isinstance(data, dict):
        raise MoveError("move design is not an object")
    steps = []
    for item in data.get("steps") or []:
        if not isinstance(item, dict) or item.get("pose") not in POSES:
            continue
        try:
            ms = int(float(item.get("ms", 400)))
        except (TypeError, ValueError):
            ms = 400
        steps.append((item["pose"], max(MIN_MS, min(MAX_MS, ms))))
        if len(steps) >= MAX_STEPS:
            break
    if len(steps) < MIN_STEPS:
        raise MoveError("move design has no usable steps")
    try:
        repeat = int(float(data.get("repeat", 1)))
    except (TypeError, ValueError):
        repeat = 1
    repeat = max(1, min(MAX_REPEAT, repeat))
    one_round = sum(ms for _, ms in steps)
    repeat = max(1, min(repeat, MAX_TOTAL_MS // one_round))
    description = " ".join(str(data.get("description") or "").split())[:MAX_DESCRIPTION]
    emotion = data.get("emotion") if data.get("emotion") in EMOTIONS else "happy"
    return MoveDesign(
        name=clean_name(data.get("name"), existing_builtin),
        description=description,
        emotion=emotion,
        repeat=repeat,
        steps=steps,
    )


def pose_help() -> str:
    return "\n".join(f"- {name}: {desc}" for name, (_, desc) in POSES.items())
