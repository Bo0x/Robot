"""Sesame Brain: chat with the robot using a local AI model.

Run from the brain/ folder:
    python -m sesame_brain                       # robot at sesame-robot.local, type to chat
    python -m sesame_brain --talk                # press Enter and speak
    python -m sesame_brain --listen              # hands-free: "Sesame, do a dance!"
    python -m sesame_brain --internet --city Lyon
    python -m sesame_brain --dry-run             # no robot needed
    python -m sesame_brain --install-clips       # save voice clips on the robot, for when the PC is off

With the robot's eyes and ears (firmware/sesame-head) the PC can be in another
room: Sesame listens through the robot's microphone and copy-me uses its camera.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import random
import os
import queue
import sys
import threading
import time

from . import clips, speech
from .head import DEFAULT_ADDRESS as DEFAULT_HEAD, Head, find_head
from .internet import Internet
from .llm import DEFAULT_MODEL, DEFAULT_OLLAMA_URL, Brain, LLMError, Plan
from .robot import (COMMANDS, EMOTIONS, MOVE_NAME_RE, WALK_COMMANDS, DryRunRobot,
                    Robot, RobotError, perform)

JOKE_PAUSE_S = 1.2        # suspense before the punchline
AWAKE_AFTER_QUESTION_S = 15.0  # hands-free: time to answer a question or guess a riddle
MAX_SONG_DANCES = 6

HELP = """Type a sentence and Sesame will answer and move. Commands:
  /joke, /riddle      ask for a joke or a riddle
  /song [about]       a song, e.g. /song about dinosaurs
  /story [about]      a short story
  /moves              list the robot's moves (built-in and learned)
  /do <move> [sec]    run a move directly, e.g. /do forward 2
  /face <emotion>     show a face, e.g. /face love
  /copyme [sec]       Sesame copies your arms through its camera (or the webcam)
  /invent <idea>      make up a new move, e.g. /invent a sleepy stretch
  /forget <move>      delete a learned move from the robot
  /internet on|off    allow Wikipedia and weather lookups
  /volume <0-100>     the robot speaker's volume
  /sound <name>       a robot noise or saved clip, e.g. /sound giggle
  /clips              what the robot can say without the PC
  /clips install      record a starter set of phrases and jokes onto the robot
  /clip <name> <text> record your own, e.g. /clip wave Hello Emma!
  /clip delete <name> delete a saved clip
  /stop               stop moving (and talking)
  /status             show the robot's status
  /reset              forget the conversation
  /quit               leave (Ctrl+C also stops the robot)"""


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="sesame_brain", description="Chat with Sesame using a local AI model.")
    p.add_argument("--robot", default=os.environ.get("SESAME_ROBOT", "sesame-robot.local"),
                   help="robot address (default: sesame-robot.local, or 192.168.4.1 on the robot's own Wi-Fi)")
    p.add_argument("--dry-run", action="store_true", help="no robot: print what it would do")
    p.add_argument("--wait-for-robot", action="store_true", default=_env_flag("SESAME_WAIT"),
                   help="if the robot is off, wait for it instead of starting without it")
    p.add_argument("--head", default=os.environ.get("SESAME_HEAD", "auto"),
                   help="the robot's eyes and ears (firmware/sesame-head): an address, "
                        f"'auto' (look for {DEFAULT_HEAD}) or 'none'")
    p.add_argument("--head-key", default=os.environ.get("SESAME_HEAD_KEY", ""),
                   help="the HEAD_KEY set in the head's firmware, if any")
    p.add_argument("--model", default=os.environ.get("SESAME_MODEL", DEFAULT_MODEL),
                   help=f"Ollama model (default: {DEFAULT_MODEL})")
    p.add_argument("--ollama", default=os.environ.get("OLLAMA_HOST_URL", DEFAULT_OLLAMA_URL),
                   help=f"Ollama address (default: {DEFAULT_OLLAMA_URL})")

    g = p.add_argument_group("speaking")
    g.add_argument("--no-voice", action="store_true", help="don't speak replies out loud")
    g.add_argument("--speaker", choices=("auto", "robot", "pc"),
                   default=os.environ.get("SESAME_SPEAKER", "auto"),
                   help="where Sesame's voice comes from (default: auto = the robot if it has a speaker)")
    g.add_argument("--voice", default=os.environ.get("SESAME_VOICE"),
                   help="Windows voice name to use (see --list-voices)")
    g.add_argument("--list-voices", action="store_true", help="list installed Windows voices and exit")
    g.add_argument("--install-clips", action="store_true",
                   help="save the starter voice clips on the robot (it can then talk a little "
                        "without the PC) and exit")

    g = p.add_argument_group("listening (microphone, needs requirements-voice.txt)")
    g.add_argument("--talk", action="store_true", default=_env_flag("SESAME_TALK"),
                   help="push-to-talk: press Enter on an empty line, then speak")
    g.add_argument("--listen", action="store_true", default=_env_flag("SESAME_LISTEN"),
                   help='hands-free: always listening for "Sesame, ..."')
    g.add_argument("--wake-word", default=os.environ.get("SESAME_WAKE_WORD", "sesame"),
                   help="word that starts a request in hands-free mode (default: sesame)")
    g.add_argument("--whisper-model", default=os.environ.get("SESAME_WHISPER_MODEL", "small.en"),
                   help="speech recognition model: base.en, small.en (default), medium.en, large-v3")
    g.add_argument("--whisper-device", choices=("auto", "cuda", "cpu"), default="auto",
                   help="run speech recognition on the GPU (cuda) or CPU (default: auto)")
    g.add_argument("--mic", type=int, default=None,
                   help="a microphone on this PC (see --list-mics) instead of the robot's")
    g.add_argument("--list-mics", action="store_true", help="list microphones and exit")

    g = p.add_argument_group("copy me (camera, needs requirements-camera.txt)")
    g.add_argument("--camera", default=os.environ.get("SESAME_CAMERA"),
                   help="a webcam number on this PC (default: the robot's camera if it has one, else 0)")
    g.add_argument("--no-camera", action="store_true", help="disable copy-me")
    g.add_argument("--no-mirror", action="store_true",
                   help="copy-me: your left arm moves the robot's left leg (default: like a mirror)")

    g = p.add_argument_group("internet (off unless enabled)")
    g.add_argument("--internet", action="store_true", default=_env_flag("SESAME_INTERNET"),
                   help="allow Wikipedia and weather lookups")
    g.add_argument("--city", default=os.environ.get("SESAME_CITY"),
                   help="town for weather questions, e.g. Lyon")

    p.add_argument("--no-invent", action="store_true", help="don't let Sesame make up new moves")
    p.add_argument("--age", type=int, default=int(os.environ.get("SESAME_AGE", "7")),
                   help="about how old the children are, to pick the right words (default: 7)")
    return p.parse_args(argv)


def camera_available() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("cv2", "mediapipe"))


def choose_output(args, robot, stop_event):
    pc = speech.PcSpeaker(args.voice)
    if args.no_voice or args.speaker == "pc":
        return pc
    if robot.speaker_info():
        print("Sesame talks through the robot's own speaker.")
        return speech.RobotSpeaker(robot, args.voice, stop_event, pc)
    if args.speaker == "robot":
        print("! The robot has no speaker (see firmware/README.md, \"Speaker\"). Using the PC speakers.")
    return pc


def connect_robot(args, sleep=time.sleep):
    if args.dry_run:
        print("Dry run: no robot, moves are printed instead.")
        return DryRunRobot()
    robot = Robot(args.robot)
    waiting = False
    while True:
        try:
            st = robot.status()
            print(f"Robot found at {robot.base_url} (firmware {st.get('firmware', 'before 2.0')})")
            return robot
        except RobotError as e:
            if args.wait_for_robot:
                if not waiting:
                    print(f"Waiting for the robot at {robot.base_url} (switch it on; Ctrl+C to quit)...")
                    waiting = True
                sleep(5.0)
                continue
            print(f"! {e}")
            print("! Continuing without the robot (dry run). Check that the robot is on and that")
            print("  this PC is on the same Wi-Fi, or start with --robot 192.168.4.1")
            return DryRunRobot()


def connect_head(args, robot) -> Head | None:
    """The robot's eyes and ears, if it has them."""
    if args.head.lower() == "none" or (args.head == "auto" and isinstance(robot, DryRunRobot)):
        return None
    address = DEFAULT_HEAD if args.head == "auto" else args.head
    # It starts with the robot but takes a few seconds longer to join the Wi-Fi.
    head = find_head(address, args.head_key, wait_s=30.0 if args.wait_for_robot else 0.0)
    if head:
        print(f"The robot's eyes and ears found at {head}: Sesame listens and sees from the robot.")
    elif args.head != "auto":
        print(f"! The robot's eyes and ears aren't answering at {address}. Using this PC's microphone and webcam.")
    return head


class Session:
    def __init__(self, args, robot, brain: Brain):
        self.args = args
        self.robot = robot
        self.brain = brain
        self.voice_on = not args.no_voice and speech.available()
        self.out = speech.PcSpeaker(args.voice)  # or speech.RobotSpeaker (choose_output)
        self.head = None  # the robot's eyes and ears (head.py), if it has them
        self.stop_event = threading.Event()
        self.events: queue.Queue = queue.Queue()
        self.listener = None   # voice.HandsFreeListener
        self.mic = None
        self.detector = None
        self.transcriber = None

    # -- small helpers -----------------------------------------------------

    def safe(self, fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except RobotError as e:
            print(f"   ! {e}")
            return None

    def refresh_moves(self) -> None:
        try:
            info = self.robot.moves()
        except RobotError:
            return
        self.brain.set_custom_moves(info.get("custom", []), info.get("descriptions", {}))

    @contextlib.contextmanager
    def audio(self):
        """While the PC plays sound, the microphone doesn't listen (no answering itself)."""
        if self.listener:
            self.listener.pause()
        try:
            yield
        finally:
            if self.listener:
                self.listener.resume()

    def say(self, text: str, emotion: str = "happy") -> None:
        print(f"Sesame: {text}")
        if not text:
            return
        self.safe(self.robot.face, "talk_" + emotion)
        if self.voice_on:
            with self.audio():
                self.out.speak(text)
        else:
            time.sleep(min(3.0, 0.3 + 0.25 * len(text.split())))

    def emergency_stop(self) -> None:
        """Called from the voice thread when someone says "stop"."""
        self.stop_event.set()
        print("\n   (heard: stop)")
        self.safe(self.robot.command, "stop")

    def wait(self, seconds: float) -> None:
        self.stop_event.wait(seconds)

    # -- doing things ----------------------------------------------------

    def act_out(self, plan: Plan) -> None:
        if plan.kind == "song":
            self.sing(plan)
        else:
            if plan.kind == "joke":
                self.tell_joke(plan)
            elif plan.kind == "riddle":
                self.say(plan.say, plan.emotion)
                print("   (riddle: what's your guess?)")
            else:
                self.say(plan.say, plan.emotion)
            self.safe(self.robot.face, "thinking" if plan.kind == "riddle" else plan.emotion)
            self.run_actions(plan.actions)
        if self.listener:
            waiting = plan.kind == "riddle" or plan.say.rstrip().endswith("?")
            self.listener.stay_awake(AWAKE_AFTER_QUESTION_S if waiting else None)

    def run_actions(self, actions) -> None:
        for action in actions:
            if self.stop_event.is_set():
                break
            label = action.command + (f" {action.seconds:g}s" if action.seconds else "")
            print(f"   -> {label}")
            try:
                if action.command == "invent_move":
                    self.invent(action.name, action.idea)
                elif action.command == "copy_me":
                    self.copy_me(action.seconds or 60)
                else:
                    perform(self.robot, action.command, action.seconds, sleep=self.wait)
            except RobotError as e:
                print(f"   ! {e}")
                break

    def tell_joke(self, plan: Plan) -> None:
        self.say(plan.say, "happy")
        self.safe(self.robot.face, "thinking")  # ...wait for it...
        self.wait(JOKE_PAUSE_S)
        self.say(plan.punchline, "excited")
        if self.voice_on:
            with self.audio():
                self.out.sound("rimshot")
                if random.random() < 0.5:
                    self.out.laugh()

    def sing(self, plan: Plan) -> None:
        """Dance (looping the plan's moves) while singing, then do the rest."""
        self.say(plan.say, plan.emotion)
        dances = [a for a in plan.actions
                  if a.command not in WALK_COMMANDS and a.command not in ("invent_move", "copy_me")]
        later = [a for a in plan.actions if a not in dances]
        song_done = threading.Event()

        def dance():
            for _ in range(MAX_SONG_DANCES):
                for action in dances:
                    if song_done.is_set() or self.stop_event.is_set():
                        return
                    try:
                        perform(self.robot, action.command, sleep=self.wait)
                    except RobotError as e:
                        print(f"   ! {e}")
                        return

        for line in plan.lyrics:
            print(f"   ~ {line} ~")
        dancer = threading.Thread(target=dance, daemon=True)
        if dances:
            print("   -> dancing: " + ", ".join(a.command for a in dances))
            dancer.start()
        else:
            self.safe(self.robot.face, "talk_happy")
        try:
            if self.voice_on:
                with self.audio():
                    self.out.sing(plan.lyrics, plan.tune)
            else:
                self.wait(0.5 * len(plan.lyrics))
        finally:
            song_done.set()
        if dances:
            dancer.join(timeout=20)
        self.safe(self.robot.face, plan.emotion)
        self.run_actions(later)

    def invent(self, name: str, idea: str) -> None:
        print("   (designing a new move...)")
        self.safe(self.robot.face, "thinking")
        try:
            design = self.brain.design_move(name, idea)
        except LLMError as e:
            print(f"   ! {e}")
            return
        steps = ", ".join(f"{pose} {ms}ms" for pose, ms in design.steps)
        print(f"   new move '{design.name}': {design.description}")
        print(f"     [{steps}] x{design.repeat}")
        try:
            self.robot.add_move(design.to_robot_json())
        except RobotError as e:
            print(f"   ! {e}")
            if "too many" in str(e):
                print("   My memory is full! Delete a move with /forget <name> (see /moves).")
            return
        self.refresh_moves()
        perform(self.robot, design.name, sleep=self.wait)

    def copy_me(self, seconds: float) -> None:
        if self.args.no_camera:
            print("   ! copy-me is disabled (--no-camera)")
            return
        from .copyme import CopyMeError, run_copy_me
        camera = self.args.camera
        rotate = 0
        if camera is None:
            camera = self.head.stream_url() if self.head else 0
            rotate = self.head.rotate if self.head else 0
        try:
            run_copy_me(self.robot, seconds=seconds, camera=camera, rotate=rotate,
                        mirror=not self.args.no_mirror, should_stop=self.stop_event.is_set)
        except CopyMeError as e:
            print(f"   ! {e}")
            self.say("Oops, I can't see you right now!", "confused")

    # -- input -----------------------------------------------------------

    def start_voice(self) -> bool:
        from . import voice
        try:
            print(f"Loading speech recognition ({self.args.whisper_model}; the first time it downloads)...")
            self.transcriber = voice.Transcriber(self.args.whisper_model, self.args.whisper_device)
            print(f"   speech recognition on the {self.transcriber.device.upper()}")
            if self.head and self.args.mic is None:
                from .head import NetworkMicrophone
                self.mic = NetworkMicrophone(self.head)
                print("   listening through the robot's own microphone")
            else:
                self.mic = voice.Microphone(self.args.mic)
            self.mic.start()
            self.detector = voice.SpeechDetector()
        except voice.VoiceError as e:
            print(f"! {e}")
            return False
        if self.args.listen:
            self.listener = voice.HandsFreeListener(
                self.mic, self.transcriber,
                on_text=lambda t: self.events.put(("voice", t)),
                on_stop=self.emergency_stop,
                wake_word=self.args.wake_word,
            )
            self.listener.start()
        else:
            self.mic.pause()  # only record while push-to-talk is active
        return True

    def record_and_transcribe(self) -> str:
        from . import voice
        self.mic.resume()
        self.safe(self.robot.face, "happy")
        print("   (listening... speak now)")
        try:
            audio = voice.record_utterance(self.mic, self.detector)
        finally:
            self.mic.pause()
        if audio is None:
            print("   (I didn't hear anything)")
            return ""
        print("   (understanding...)")
        text = self.transcriber.transcribe(audio)
        if voice.is_stop(text):
            self.safe(self.robot.command, "stop")
            return ""
        return text

    def keyboard_thread(self) -> None:
        while True:
            try:
                line = input()
            except (EOFError, KeyboardInterrupt):
                self.events.put(("quit", ""))
                return
            self.events.put(("typed", line))

    def next_input(self) -> tuple[str, str]:
        if self.listener:
            while True:
                try:
                    return self.events.get(timeout=0.5)  # a timeout keeps Ctrl+C working on Windows
                except queue.Empty:
                    continue
                except KeyboardInterrupt:
                    return ("quit", "")
        prompt = "You (Enter = talk): " if self.mic else "You: "
        try:
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            return ("quit", "")
        if self.mic and not line.strip():
            return ("voice", self.record_and_transcribe() or "\0")
        return ("typed", line)

    # -- main loop -------------------------------------------------------

    def handle_text(self, text: str, source: str) -> None:
        if source == "voice":
            if text == "":
                self.say("Yes?", "happy")
                return
            print(f"You (voice): {text}")
        self.stop_event.clear()
        self.safe(self.robot.face, "thinking")
        plan = self.brain.ask(text, on_lookup=lambda p: self.say(p.say or "Let me check!", "thinking"))
        self.act_out(plan)

    def run(self) -> None:
        if self.listener:
            threading.Thread(target=self.keyboard_thread, daemon=True).start()
            print(f'Listening! Say "{self.args.wake_word.capitalize()}, ..." or type. '
                  'Saying "stop" always stops the robot.')
        while True:
            kind, text = self.next_input()
            if kind == "quit":
                break
            text = text.strip() if kind == "typed" else text
            if (kind == "typed" and not text) or text == "\0":
                continue
            try:
                if kind == "typed" and text.startswith("/"):
                    if not self.handle_slash(text):
                        break
                    continue
                self.handle_text(text, kind)
            except LLMError as e:
                print(f"! {e}")
                self.safe(self.robot.face, "confused")
            except KeyboardInterrupt:
                print("\nStopping.")
                self.safe(self.robot.command, "stop")
                if self.listener:
                    break  # the keyboard thread already ended

    def clips_command(self, rest) -> None:
        try:
            info = self.robot.sounds()
        except RobotError as e:
            print(f"! {e}" + (" (the robot needs firmware 2.2)" if e.code == 404 else ""))
            return
        if rest and rest[0].lower() == "install":
            print("Recording phrases on this PC and saving them on the robot...")
            try:
                saved, skipped = clips.install(self.robot, voice=self.args.voice)
            except RobotError as e:
                print(f"! {e}")
                return
            print(f"Saved {len(saved)} clips" + (f", skipped {len(skipped)}." if skipped else "."))
            info = self.safe(self.robot.sounds) or info
        print(clips.describe(info))

    def handle_slash(self, line: str) -> bool:
        """Returns False when the user wants to quit."""
        parts = line[1:].split()
        cmd, rest = (parts[0].lower(), parts[1:]) if parts else ("help", [])
        self.stop_event.clear()
        if cmd in ("quit", "exit", "q"):
            return False
        if cmd == "moves":
            self.refresh_moves()
            print("Moves:", ", ".join(COMMANDS))
            for name, desc in self.brain.custom_moves.items():
                print(f"Learned: {name}" + (f" - {desc}" if desc else ""))
            print("Emotions:", ", ".join(EMOTIONS))
        elif cmd == "do" and rest and (rest[0] in COMMANDS or rest[0] in self.brain.custom_moves):
            seconds = rest[1] if len(rest) > 1 else None
            self.safe(perform, self.robot, rest[0], seconds, sleep=self.wait)
        elif cmd == "do":
            print("Unknown move. Type /moves to see them.")
        elif cmd == "face" and rest and (rest[0] in EMOTIONS or rest[0].removeprefix("talk_") in EMOTIONS):
            self.safe(self.robot.face, rest[0])
        elif cmd == "face":
            print("Unknown emotion. Type /moves to see them.")
        elif cmd in ("joke", "riddle", "song", "story"):
            topic = " ".join(rest)
            ask = {"joke": "Tell me a joke!", "riddle": "Ask me a riddle!",
                   "song": "Sing me a song" + (f" {topic}" if topic else "") + "!",
                   "story": "Tell me a story" + (f" {topic}" if topic else "") + "!"}[cmd]
            print(f"You: {ask}")
            try:
                self.handle_text(ask, "typed")
            except LLMError as e:
                print(f"! {e}")
        elif cmd == "copyme":
            seconds = 60.0
            if rest:
                try:
                    seconds = max(5.0, min(600.0, float(rest[0])))
                except ValueError:
                    pass
            self.copy_me(seconds)
        elif cmd == "invent":
            self.invent("", " ".join(rest) or "a fun new move")
        elif cmd == "forget" and rest:
            name = rest[0].lower()
            if name in COMMANDS or not MOVE_NAME_RE.match(name):
                print("Only learned moves can be forgotten.")
            else:
                try:
                    self.robot.delete_move(name)
                    print(f"Forgot '{name}'.")
                except RobotError as e:
                    print(f"! {e}")
                self.refresh_moves()
        elif cmd == "internet":
            if rest and rest[0].lower() in ("on", "off"):
                on = rest[0].lower() == "on"
                self.brain.internet = Internet(self.args.city) if on else None
            print("Internet lookups are " + ("ON (Wikipedia, weather)" if self.brain.internet else "OFF"))
        elif cmd == "volume":
            if not isinstance(self.out, speech.RobotSpeaker):
                print("Volume works for the robot's speaker; use the PC's volume for the PC speakers.")
            elif rest and rest[0].isdigit():
                self.safe(self.robot.set_volume, int(rest[0]))
                self.out.speak("Is this loud enough?")
            else:
                print("Usage: /volume 0-100")
        elif cmd == "sound" and rest:
            try:
                self.robot.play_sound(rest[0].lower())
            except RobotError as e:
                print(f"! {e}")
        elif cmd == "clips":
            self.clips_command(rest)
        elif cmd == "clip" and len(rest) >= 2 and rest[0].lower() == "delete":
            try:
                self.robot.delete_clip(rest[1].lower())
                print(f"Deleted the clip '{rest[1].lower()}'.")
            except RobotError as e:
                print(f"! {e}")
        elif cmd == "clip" and len(rest) >= 2:
            try:
                r = clips.save_phrase(self.robot, rest[0], " ".join(rest[1:]), self.args.voice)
                print(f"Saved '{rest[0].lower()}' on the robot ({r.get('seconds', '?')} s).")
                self.safe(self.robot.play_sound, rest[0].lower())
            except RobotError as e:
                print(f"! {e}")
        elif cmd == "clip":
            print("Usage: /clip <name> <words to say>  (name it after a move, e.g. wave, to hear it "
                  "during that move)")
        elif cmd == "stop":
            self.safe(self.robot.command, "stop")
        elif cmd == "status":
            st = self.safe(self.robot.status)
            if st is not None:
                print(st)
        elif cmd == "reset":
            self.brain.history.clear()
            print("Conversation forgotten.")
        else:
            print(HELP)
        return True


def install_clips(args, robot) -> int:
    if not args.dry_run and not isinstance(robot, Robot):
        return 1  # robot not found: connect_robot already said why
    print("Recording phrases on this PC and saving them on the robot...")
    try:
        saved, skipped = clips.install(robot, voice=args.voice)
        print(f"Saved {len(saved)} clips" + (f", skipped {len(skipped)}." if skipped else "."))
        print(clips.describe(robot.sounds()))
    except RobotError as e:
        print(f"! {e}" + (" (the robot needs firmware 2.2)" if e.code == 404 else ""))
        return 1
    return 0 if saved else 1


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.list_voices:
        voices = speech.list_voices()
        print("\n".join(voices) if voices else "No Windows voices found (Windows only).")
        return 0
    if args.list_mics:
        from .voice import list_microphones
        mics = list_microphones()
        print("\n".join(mics) if mics else "No microphones found (or requirements-voice.txt not installed).")
        return 0

    try:
        robot = connect_robot(args)
    except KeyboardInterrupt:
        return 0
    if args.install_clips:
        return install_clips(args, robot)
    head = connect_head(args, robot)
    if head and not (args.talk or args.listen):
        args.listen = True  # the kids are with the robot, not at the keyboard
        print("Hands-free listening is on: say \"Sesame, ...\" near the robot.")
    camera = not args.no_camera and camera_available()
    brain = Brain(model=args.model, ollama_url=args.ollama,
                  internet=Internet(args.city) if args.internet else None,
                  camera=camera, can_invent=not args.no_invent, age=args.age)
    session = Session(args, robot, brain)
    session.head = head
    session.out = choose_output(args, robot, session.stop_event)
    session.refresh_moves()

    print(f"Loading {args.model} in Ollama (the first time can take a minute)...")
    try:
        brain.warm_up()
    except LLMError as e:
        print(f"! {e}")
        return 1

    if (args.talk or args.listen) and not session.start_voice():
        print("! Continuing with typing only.")
    print("Internet lookups: " + ("ON" if brain.internet else "off (start with --internet to allow)"))
    if not camera and not args.no_camera:
        print("Copy-me: off (pip install -r requirements-camera.txt to enable)")
    print("Ready! Type /help for commands.\n")
    session.safe(robot.face, "happy")
    try:
        session.run()
    finally:
        session.safe(robot.command, "stop")
        if session.listener:
            session.listener.stop()
        if session.mic:
            session.mic.stop()
    print("Bye!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
