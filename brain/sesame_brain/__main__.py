"""Sesame Brain: chat with the robot using a local AI model.

Run from the brain/ folder:
    python -m sesame_brain                       # robot at sesame-robot.local
    python -m sesame_brain --robot 192.168.4.1   # robot's own Wi-Fi network
    python -m sesame_brain --dry-run             # no robot needed
"""

from __future__ import annotations

import argparse
import os
import sys
import time

from . import speech
from .llm import DEFAULT_MODEL, DEFAULT_OLLAMA_URL, Brain, LLMError, Plan
from .robot import (COMMANDS, EMOTIONS, WALK_COMMANDS, DryRunRobot, Robot,
                    RobotError, perform)

HELP = """Type a sentence and Sesame will answer and move. Commands:
  /moves            list the robot's moves
  /do <move> [sec]  run a move directly, e.g. /do forward 2
  /face <emotion>   show a face, e.g. /face love
  /stop             stop moving
  /status           show the robot's status
  /reset            forget the conversation
  /quit             leave (Ctrl+C also stops the robot)"""


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="sesame_brain", description="Chat with Sesame using a local AI model.")
    p.add_argument("--robot", default=os.environ.get("SESAME_ROBOT", "sesame-robot.local"),
                   help="robot address (default: sesame-robot.local, or 192.168.4.1 on the robot's own Wi-Fi)")
    p.add_argument("--dry-run", action="store_true", help="no robot: print what it would do")
    p.add_argument("--model", default=os.environ.get("SESAME_MODEL", DEFAULT_MODEL),
                   help=f"Ollama model (default: {DEFAULT_MODEL})")
    p.add_argument("--ollama", default=os.environ.get("OLLAMA_HOST_URL", DEFAULT_OLLAMA_URL),
                   help=f"Ollama address (default: {DEFAULT_OLLAMA_URL})")
    p.add_argument("--no-voice", action="store_true", help="don't speak replies through the PC speakers")
    p.add_argument("--voice", default=os.environ.get("SESAME_VOICE"),
                   help="Windows voice name to use (see --list-voices)")
    p.add_argument("--list-voices", action="store_true", help="list installed Windows voices and exit")
    return p.parse_args(argv)


def connect_robot(args):
    if args.dry_run:
        print("Dry run: no robot, moves are printed instead.")
        return DryRunRobot()
    robot = Robot(args.robot)
    try:
        robot.status()
        print(f"Robot found at {robot.base_url}")
        return robot
    except RobotError as e:
        print(f"! {e}")
        print("! Continuing without the robot (dry run). Check that the robot is on and that")
        print("  this PC is on the same Wi-Fi, or start with --robot 192.168.4.1")
        return DryRunRobot()


def safe(fn, *a):
    try:
        fn(*a)
    except RobotError as e:
        print(f"   ! {e}")


def act_out(robot, plan: Plan, voice_on: bool, voice: str | None):
    print(f"Sesame: {plan.say}")
    if plan.say:
        safe(robot.face, "talk_" + plan.emotion)
        if voice_on:
            speech.speak(plan.say, voice)
        else:
            time.sleep(min(3.0, 0.3 + 0.25 * len(plan.say.split())))
    safe(robot.face, plan.emotion)
    for action in plan.actions:
        label = action.command + (f" {action.seconds:g}s" if action.seconds else "")
        print(f"   -> {label}")
        try:
            perform(robot, action.command, action.seconds)
        except RobotError as e:
            print(f"   ! {e}")
            break


def handle_slash(line: str, robot, brain: Brain) -> bool:
    """Returns False when the user wants to quit."""
    parts = line[1:].split()
    cmd, rest = (parts[0].lower(), parts[1:]) if parts else ("help", [])
    if cmd in ("quit", "exit", "q"):
        return False
    if cmd == "moves":
        print("Moves:", ", ".join(COMMANDS))
        print("Emotions:", ", ".join(EMOTIONS))
    elif cmd == "do" and rest and rest[0] in COMMANDS:
        seconds = rest[1] if len(rest) > 1 else None
        try:
            perform(robot, rest[0], seconds)
        except RobotError as e:
            print(f"! {e}")
    elif cmd == "do":
        print("Unknown move. Type /moves to see them.")
    elif cmd == "face" and rest and (rest[0] in EMOTIONS or rest[0].removeprefix("talk_") in EMOTIONS):
        safe(robot.face, rest[0])
    elif cmd == "face":
        print("Unknown emotion. Type /moves to see them.")
    elif cmd == "stop":
        safe(robot.command, "stop")
    elif cmd == "status":
        try:
            print(robot.status())
        except RobotError as e:
            print(f"! {e}")
    elif cmd == "reset":
        brain.history.clear()
        print("Conversation forgotten.")
    else:
        print(HELP)
    return True


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.list_voices:
        voices = speech.list_voices()
        print("\n".join(voices) if voices else "No Windows voices found (Windows only).")
        return 0

    voice_on = not args.no_voice and speech.available()
    robot = connect_robot(args)
    brain = Brain(model=args.model, ollama_url=args.ollama)

    print(f"Loading {args.model} in Ollama (the first time can take a minute)...")
    try:
        brain.warm_up()
    except LLMError as e:
        print(f"! {e}")
        return 1

    print("Ready! Type /help for commands.\n")
    safe(robot.face, "happy")
    while True:
        try:
            line = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        try:
            if line.startswith("/"):
                if not handle_slash(line, robot, brain):
                    break
                continue
            safe(robot.face, "thinking")
            plan = brain.ask(line)
            act_out(robot, plan, voice_on, args.voice)
        except LLMError as e:
            print(f"! {e}")
            safe(robot.face, "confused")
        except KeyboardInterrupt:
            print("\nStopping.")
            safe(robot.command, "stop")

    safe(robot.command, "stop")
    print("Bye!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
