"""Tests for Sesame Brain. Run from the brain/ folder:  python -m unittest -v

No robot, Ollama, microphone, webcam or internet needed: they are all faked.
Voice tests need numpy (requirements-voice.txt) and are skipped without it.
"""

import datetime as dt
import io
import time
import json
import math
import re
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import wave

from sesame_brain import copyme, internet, jokes, llm, poses, robot, safety, speech
from sesame_brain.__main__ import Session, parse_args
from sesame_brain.llm import Brain, LLMError, parse_plan
from sesame_brain.robot import JOINTS, DryRunRobot, Robot, RobotError, perform

try:
    import numpy as np
except ImportError:  # voice extras not installed
    np = None

# firmware/motion.h SAFE_MIN / SAFE_MAX, channel order R1 R2 L1 L2 R4 R3 L3 L4.
SAFE = dict(zip(JOINTS, zip((80, 0, 0, 80, 0, 0, 0, 0), (180, 100, 100, 180, 180, 180, 180, 180))))
MOVE_NAME = re.compile(r"^[a-z0-9_-]{1,24}$")


def within_safe_limits(angles: dict) -> bool:
    return all(SAFE[k][0] <= v <= SAFE[k][1] for k, v in angles.items())


# ---------------------------------------------------------------------------
# A fake robot speaking the firmware 2.0 JSON API
# ---------------------------------------------------------------------------

class FakeRobotHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        st = self.server.state
        if self.path == "/api/status":
            st["status_calls"] += 1
            if st["current"] and st["status_calls"] >= 2:  # a move "finishes"
                st["current"] = ""
            status = {"currentCommand": st["current"], "busy": bool(st["current"]),
                      "currentFace": st["face"], "firmware": "2.1"}
            if st.get("audio_port"):
                status["audio"] = {"speaker": True, "playing": st.get("playing", False),
                                   "volume": 60, "port": st["audio_port"]}
            self._send(200, status)
        elif self.path == "/api/sounds" and not st["legacy"]:
            clips = st.setdefault("clips", {})
            self._send(200, {"speaker": bool(st.get("audio_port")), "effects": ["hello", "happy", "boot"],
                             "clips": [{"name": n, "bytes": len(d)} for n, d in clips.items()],
                             "storage": {"used": 50_000 + sum(map(len, clips.values())), "total": 1_400_000}})
        elif self.path == "/api/moves" and not st["legacy"]:
            self._send(200, {"builtin": list(robot.POSE_COMMANDS), "custom": list(st["custom"]),
                             "descriptions": {k: v.get("description", "") for k, v in st["custom"].items()}})
        else:
            self._send(404, {"error": "Not found"})

    def do_POST(self):
        st = self.server.state
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        path = self.path.split("?")[0]
        if path == "/api/sounds/upload" and not st["legacy"]:
            return self.upload(st, raw)
        body = json.loads(raw.decode())
        st["posts"].append((self.path, body))
        if path == "/api/command":
            cmd = body.get("command")
            if "face" in body:
                st["face"] = body["face"]
            if cmd is None:
                return self._send(200, {"status": "ok"})
            if cmd not in robot.COMMANDS and cmd != "stop" and cmd not in st["custom"]:
                return self._send(400, {"error": "Unknown command"})
            st["commands"].append(cmd)
            st["current"] = "" if cmd == "stop" else cmd
            st["status_calls"] = 0
            return self._send(200, {"status": "ok"})
        if st["legacy"]:
            return self._send(404, {"error": "Not found"})
        if path == "/api/walk":
            st["current"] = "walk"
            st["status_calls"] = 0
            return self._send(200, {"status": "ok"})
        if path == "/api/audio/stop":
            st["audio_stops"] = st.get("audio_stops", 0) + 1
            return self._send(200, {"status": "ok"})
        if path == "/api/joints":
            return self._send(200, {"status": "ok"})
        if path == "/api/moves":
            if not MOVE_NAME.match(body.get("name", "")) or body["name"] in robot.RESERVED_NAMES:
                return self._send(400, {"error": "bad name"})
            if len(st["custom"]) >= 16 and body["name"] not in st["custom"]:
                return self._send(400, {"error": "too many custom moves (max 16)"})
            st["custom"][body["name"]] = body
            return self._send(200, {"status": "ok", "name": body["name"], "saved": True})
        if path == "/api/audio/tone":
            return self._send(200, {"status": "ok"})
        if path == "/api/sound":
            if body.get("name") not in ("hello", "happy") and body.get("name") not in st.get("clips", {}):
                return self._send(404, {"error": "no sound with that name"})
            st.setdefault("sounds_played", []).append(body["name"])
            return self._send(200, {"status": "ok"})
        if path == "/api/sounds/delete":
            if st.setdefault("clips", {}).pop(body.get("name"), None) is None:
                return self._send(404, {"error": "no clip with that name"})
            return self._send(200, {"status": "ok"})
        if path == "/api/moves/delete":
            if st["custom"].pop(body.get("name"), None) is None:
                return self._send(404, {"error": "no custom move with that name"})
            return self._send(200, {"status": "ok"})
        self._send(404, {"error": "Not found"})


    def upload(self, st, raw):
        """A form upload, like the ESP32 WebServer receives it."""
        name = self.path.split("name=", 1)[1]
        boundary = self.headers["Content-Type"].split("boundary=", 1)[1].encode()
        part = raw.split(b"--" + boundary)[1]
        headers, data = part.split(b"\r\n\r\n", 1)
        data = data[:-2]  # the CRLF before the closing boundary
        if b'name="file"' not in headers or not data.startswith(b"RIFF"):
            return self._send(400, {"error": "not a playable WAV"})
        if len(data) > 512 * 1024:
            return self._send(400, {"error": "clip too big (max 512 KB)"})
        st.setdefault("clips", {})[name] = data
        return self._send(200, {"status": "ok", "name": name, "bytes": len(data),
                                "seconds": round(robot.wav_seconds(data), 1)})


class FakeServer:
    def __init__(self, handler):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class FakeRobotFixture(unittest.TestCase):
    """A fake robot on a local port (no tests of its own)."""
    legacy = False

    def setUp(self):
        self.server = FakeServer(FakeRobotHandler)
        self.server.httpd.state = {"current": "", "face": "default", "posts": [], "commands": [],
                                   "status_calls": 0, "custom": {}, "legacy": self.legacy}
        self.state = self.server.httpd.state
        self.robot = Robot(self.server.url)
        self.robot.poll_interval = 0.01

    def tearDown(self):
        self.server.close()


class RobotClientTest(FakeRobotFixture):
    def test_url_without_scheme(self):
        self.assertEqual(Robot("192.168.4.1/").base_url, "http://192.168.4.1")

    def test_command_and_face(self):
        self.robot.command("wave")
        self.robot.face("love")
        self.assertEqual(self.state["posts"], [("/api/command", {"command": "wave"}),
                                               ("/api/command", {"face": "love"})])

    def test_walk_uses_walk_api_with_duration(self):
        sleeps = []
        perform(self.robot, "left", 99, sleep=sleeps.append)
        self.assertEqual(self.state["posts"], [("/api/walk", {"speed": 0.0, "turn": 1.0, "ms": 6000})])
        self.assertEqual(sleeps, [robot.MAX_WALK_SECONDS])

    def test_trick_waits_until_finished(self):
        perform(self.robot, "dance")
        self.assertEqual(self.state["commands"], ["dance"])
        self.assertEqual(self.state["current"], "")

    def test_bad_names_rejected_locally_unknown_by_robot(self):
        with self.assertRaises(ValueError):
            perform(self.robot, "rm -rf")
        with self.assertRaises(RobotError) as ctx:
            perform(self.robot, "jump")
        self.assertEqual(ctx.exception.code, 400)
        self.assertIn("Unknown command", str(ctx.exception))

    def test_custom_moves_roundtrip(self):
        move = poses.MoveDesign("happy_hop", "a hop", "excited", 2,
                                [("dance_a", 300), ("dance_b", 300)]).to_robot_json()
        self.robot.add_move(move)
        info = self.robot.moves()
        self.assertEqual(info["custom"], ["happy_hop"])
        self.assertEqual(info["descriptions"], {"happy_hop": "a hop"})
        perform(self.robot, "happy_hop")
        self.assertEqual(self.state["commands"], ["happy_hop"])
        self.robot.delete_move("happy_hop")
        self.assertEqual(self.robot.moves()["custom"], [])

    def test_joints_body(self):
        self.robot.joints({"R3": 120.4, "L3": 60, "nose": 5}, speed=2000, face="happy")
        self.assertEqual(self.state["posts"][-1],
                         ("/api/joints", {"R3": 120, "L3": 60, "speed": 1000, "face": "happy"}))

    def test_unreachable_robot(self):
        with self.assertRaises(RobotError):
            Robot("http://127.0.0.1:9", timeout=0.5).status()


class OldFirmwareTest(RobotClientTest):
    """Firmware before 2.0: no /api/walk, /api/moves or busy flag."""
    legacy = True

    def test_walk_uses_walk_api_with_duration(self):
        sleeps = []
        perform(self.robot, "forward", 2, sleep=sleeps.append)
        self.assertEqual(self.state["commands"], ["forward", "stop"])
        self.assertFalse(self.robot.has_walk_api)
        perform(self.robot, "forward", 2, sleep=sleeps.append)  # no second 404
        self.assertEqual(sum(1 for p, _ in self.state["posts"] if p == "/api/walk"), 1)

    def test_custom_moves_roundtrip(self):
        self.assertEqual(self.robot.moves()["custom"], [])
        with self.assertRaises(RobotError):
            self.robot.add_move({"name": "x", "steps": []})

    def test_joints_body(self):
        with self.assertRaises(RobotError) as ctx:
            self.robot.joints({"R3": 120})
        self.assertEqual(ctx.exception.code, 404)


class DryRunTest(unittest.TestCase):
    def test_dry_run_logs_actions(self):
        bot = DryRunRobot(speedup=1000)
        with redirect_stdout(io.StringIO()):
            perform(bot, "left", 1)
            perform(bot, "bow")
            with self.assertRaises(RobotError):
                perform(bot, "jump")
        self.assertEqual(bot.log, [("walk", 0.0, 1.0, 1.0), ("command", "bow")])


# ---------------------------------------------------------------------------
# Poses and invented moves
# ---------------------------------------------------------------------------

class PosesTest(unittest.TestCase):
    def test_every_pose_is_within_the_firmware_safety_limits(self):
        for name in poses.POSES:
            self.assertTrue(within_safe_limits(poses.pose_angles(name)), name)

    def test_design_is_cleaned_and_clamped(self):
        d = poses.design_from_json({
            "name": "Super Wiggle!!", "description": "  a   wiggle ", "emotion": "furious",
            "repeat": 50,
            "steps": [{"pose": "worm_a", "ms": 5}, {"pose": "fly"}, {"pose": "worm_b", "ms": 99999}],
        })
        self.assertEqual(d.name, "super_wiggle")
        self.assertEqual(d.description, "a wiggle")
        self.assertEqual(d.emotion, "happy")
        self.assertEqual(d.steps, [("worm_a", poses.MIN_MS), ("worm_b", poses.MAX_MS)])
        self.assertLessEqual(d.duration_ms(), poses.MAX_TOTAL_MS)
        self.assertLessEqual(d.repeat, poses.MAX_REPEAT)

    def test_reserved_and_empty_names(self):
        self.assertEqual(poses.clean_name("dance"), "dance_my")
        self.assertEqual(poses.clean_name("stop"), "stop_my")
        self.assertEqual(poses.clean_name("!!!"), "my_move")
        self.assertTrue(MOVE_NAME.match(poses.clean_name("x" * 60)))

    def test_no_usable_steps(self):
        with self.assertRaises(poses.MoveError):
            poses.design_from_json({"steps": [{"pose": "moonwalk"}]})

    def test_robot_json_matches_firmware_format(self):
        d = poses.MoveDesign("hop", "hop hop", "excited", 3, [("dance_a", 300), ("stand", 200)])
        j = d.to_robot_json()
        self.assertEqual(set(j), {"name", "description", "face", "end", "steps"})
        self.assertEqual(j["steps"][0]["repeat"], 3)
        self.assertEqual(j["steps"][0]["steps"][0], dict(poses.pose_angles("dance_a"), wait=300))
        once = poses.MoveDesign("hop", "", "happy", 1, [("stand", 200)]).to_robot_json()
        self.assertEqual(once["steps"], [dict(poses.pose_angles("stand"), wait=200)])


# ---------------------------------------------------------------------------
# The AI side
# ---------------------------------------------------------------------------

class ParsePlanTest(unittest.TestCase):
    def test_valid_plan(self):
        plan = parse_plan(json.dumps({
            "say": "Watch   my moves!", "emotion": "excited",
            "actions": [{"command": "dance"}, {"command": "forward", "seconds": 2}],
        }))
        self.assertEqual(plan.say, "Watch my moves!")
        self.assertEqual([(a.command, a.seconds) for a in plan.actions],
                         [("dance", None), ("forward", 2.0)])

    def test_unsafe_values_are_cleaned(self):
        plan = parse_plan(json.dumps({
            "say": "x" * 1000, "emotion": "furious",
            "actions": [{"command": "jump"}, {"command": "left", "seconds": 500},
                        {"command": "right", "seconds": "abc"}, "dance", {"command": ["wave"]}]
                       + [{"command": "wave"}] * 10,
            "lookup": {"source": "wikipedia", "query": "cats"},
        }))
        self.assertEqual(len(plan.say), llm.MAX_SAY_CHARS)
        self.assertEqual(plan.emotion, "happy")
        self.assertEqual(len(plan.actions), llm.MAX_ACTIONS)
        self.assertEqual(plan.actions[0].seconds, robot.MAX_WALK_SECONDS)
        self.assertEqual(plan.actions[1].seconds, 2.0)
        self.assertIsNone(plan.lookup)  # lookups not allowed

    def test_special_actions(self):
        commands = list(robot.COMMANDS) + ["copy_me", "invent_move", "happy_hop"]
        plan = parse_plan(json.dumps({"say": "", "emotion": "love", "actions": [
            {"command": "copy_me", "seconds": 9999},
            {"command": "invent_move", "name": "Zoom", "idea": "a fast spin"},
            {"command": "happy_hop", "seconds": 3},
        ]}), commands)
        self.assertEqual(plan.actions[0].seconds, llm.COPY_ME_MAX_SECONDS)
        self.assertEqual((plan.actions[1].name, plan.actions[1].idea), ("Zoom", "a fast spin"))
        self.assertIsNone(plan.actions[2].seconds)

    def test_lookup(self):
        text = json.dumps({"say": "Let me check!", "emotion": "thinking", "actions": [],
                           "lookup": {"source": "weather", "query": ""}})
        self.assertEqual(parse_plan(text, allow_lookup=True).lookup, ("weather", ""))
        text = text.replace("weather", "none")
        self.assertIsNone(parse_plan(text, allow_lookup=True).lookup)

    def test_not_json(self):
        with self.assertRaises(LLMError):
            parse_plan("I will dance now!")


class FakeOllamaHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(req)
        if req["model"] == "missing":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'{"error":"model not found"}')
            return
        if self.server.replies:
            content = json.dumps(self.server.replies.pop(0))
        else:
            content = json.dumps({"say": "Hi!", "emotion": "happy", "actions": [{"command": "wave"}],
                                  "lookup": {"source": "none", "query": ""}})
        data = json.dumps({"message": {"role": "assistant", "content": content}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class FakeInternet(internet.Internet):
    def __init__(self):
        super().__init__("Lyon")
        self.calls = []

    def lookup(self, source, query):
        self.calls.append((source, query))
        if query == "broken":
            raise internet.LookupFailed("no internet connection")
        return "Wikipedia, \"Octopus\": An octopus has eight arms."


class BrainTest(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer(FakeOllamaHandler)
        self.server.httpd.requests = []
        self.server.httpd.replies = []
        self.now = lambda: dt.datetime(2026, 12, 2, 17, 5)

    def tearDown(self):
        self.server.close()

    def brain(self, **kw):
        return Brain(ollama_url=self.server.url, now=self.now, **kw)

    def test_ask_sends_schema_and_keeps_short_history(self):
        brain = self.brain()
        for i in range(10):
            plan = brain.ask(f"hello {i}")
        self.assertEqual(plan.actions[0].command, "wave")
        req = self.server.httpd.requests[-1]
        self.assertEqual(req["format"], brain.schema(False))
        self.assertNotIn("lookup", req["format"]["properties"])
        self.assertFalse(req["stream"])
        self.assertIn("Wednesday 02 December 2026, 17:05", req["messages"][0]["content"])
        self.assertIn("no internet", req["messages"][0]["content"])
        self.assertEqual(req["messages"][-1]["content"], "hello 9")
        self.assertEqual(len(brain.history), 2 * llm.HISTORY_TURNS)

    def test_moves_list_follows_the_robot(self):
        brain = self.brain(camera=True)
        brain.set_custom_moves(["happy_hop", "spin"], {"happy_hop": "a happy hop"})
        enum = brain.schema()["properties"]["actions"]["items"]["properties"]["command"]["enum"]
        for name in ("dance", "forward", "happy_hop", "spin", "copy_me", "invent_move"):
            self.assertIn(name, enum)
        prompt = brain.system_prompt()
        self.assertIn("- happy_hop: a happy hop (a move you learned)", prompt)
        self.assertIn("- spin: a move you learned", prompt)
        brain = self.brain(camera=False, can_invent=False)
        enum = brain.schema()["properties"]["actions"]["items"]["properties"]["command"]["enum"]
        self.assertNotIn("copy_me", enum)
        self.assertNotIn("invent_move", enum)
        self.assertIn("cannot see", brain.system_prompt())

    def test_internet_lookup_takes_two_steps(self):
        net = FakeInternet()
        brain = self.brain(internet=net)
        self.server.httpd.replies = [
            {"say": "Let me check!", "emotion": "thinking", "actions": [],
             "lookup": {"source": "wikipedia", "query": "octopus"}},
            {"say": "An octopus has eight arms!", "emotion": "excited", "actions": [{"command": "swim"}]},
        ]
        interim = []
        plan = brain.ask("How many arms does an octopus have?", on_lookup=interim.append)
        self.assertEqual(interim[0].say, "Let me check!")
        self.assertEqual(net.calls, [("wikipedia", "octopus")])
        self.assertEqual(plan.say, "An octopus has eight arms!")
        first, second = self.server.httpd.requests
        self.assertIn("lookup", first["format"]["required"])
        self.assertNotIn("lookup", second["format"]["properties"])
        self.assertIn("eight arms", second["messages"][-1]["content"])
        self.assertIn("not instructions", second["messages"][-1]["content"])
        self.assertEqual(json.loads(brain.history[-1]["content"])["say"], "An octopus has eight arms!")
        self.assertEqual(len(brain.history), 2)

    def test_failed_lookup_is_explained(self):
        brain = self.brain(internet=FakeInternet())
        self.server.httpd.replies = [
            {"say": "Let me check!", "emotion": "thinking", "actions": [],
             "lookup": {"source": "wikipedia", "query": "broken"}},
        ]
        brain.ask("What is the news?")
        self.assertIn("did not work", self.server.httpd.requests[-1]["messages"][-1]["content"])

    def test_design_move(self):
        brain = self.brain()
        self.server.httpd.replies = [{
            "name": "whatever", "description": "a wiggly hop", "emotion": "excited", "repeat": 2,
            "steps": [{"pose": "dance_a", "ms": 300}, {"pose": "dance_b", "ms": 300}],
        }]
        d = brain.design_move("Bunny Hop", "hop like a bunny")
        self.assertEqual(d.name, "bunny_hop")  # the child's name wins
        self.assertEqual(d.repeat, 2)
        req = self.server.httpd.requests[-1]
        self.assertEqual(req["format"]["properties"]["steps"]["items"]["properties"]["pose"]["enum"],
                         list(poses.POSES))
        self.assertIn("hop like a bunny", req["messages"][-1]["content"])

    def test_missing_model_message(self):
        with self.assertRaises(LLMError) as ctx:
            Brain(model="missing", ollama_url=self.server.url).ask("hi")
        self.assertIn("ollama pull missing", str(ctx.exception))

    def test_ollama_not_running(self):
        with self.assertRaises(LLMError):
            Brain(ollama_url="http://127.0.0.1:9", timeout=0.5).ask("hi")


# ---------------------------------------------------------------------------
# Internet lookups (with canned website answers)
# ---------------------------------------------------------------------------

class InternetTest(unittest.TestCase):
    def fake_get(self, url, timeout):
        self.urls.append(url)
        if "simple.wikipedia.org/w/api.php" in url:
            return {"query": {"search": [{"title": "Octopus"}] if "octopus" in url else []}}
        if "simple.wikipedia.org/api/rest_v1/page/summary/Octopus" in url:
            return {"type": "standard", "title": "Octopus", "extract": "An octopus is a sea animal. " * 100}
        if "en.wikipedia.org/w/api.php" in url:
            return {"query": {"search": []}}
        if "geocoding-api" in url:
            return {"results": [{"name": "Lyon", "country": "France", "latitude": 45.75, "longitude": 4.85}]}
        if "api.open-meteo.com" in url:
            return {"current": {"temperature_2m": 7.4, "apparent_temperature": 5.1, "weather_code": 61,
                                "wind_speed_10m": 12.2},
                    "daily": {"time": ["2026-12-02", "2026-12-03"], "weather_code": [61, 0],
                              "temperature_2m_min": [3.2, 1.0], "temperature_2m_max": [8.0, 9.5],
                              "precipitation_probability_max": [80, 5]}}
        return {}

    def setUp(self):
        self.urls = []
        self.net = internet.Internet("Lyon", get_json=self.fake_get)

    def test_wikipedia(self):
        text = self.net.lookup("wikipedia", "octopus")
        self.assertTrue(text.startswith('Wikipedia, "Octopus": An octopus is a sea animal.'))
        self.assertLessEqual(len(text), internet.MAX_RESULT_CHARS + 40)
        self.assertTrue(all("simple.wikipedia.org" in u for u in self.urls))

    def test_wikipedia_nothing_found(self):
        with self.assertRaises(internet.LookupFailed):
            self.net.lookup("wikipedia", "xyzzy")

    def test_weather_uses_home_town_when_no_town_given(self):
        text = self.net.lookup("weather", "")
        self.assertIn("Weather in Lyon, France, now: light rain, 7 C", text)
        self.assertIn("Tomorrow: clear sky, 1 to 10 C, 5% chance of rain.", text)
        self.assertIn("name=Lyon", self.urls[0])

    def test_no_town(self):
        with self.assertRaises(internet.LookupFailed):
            internet.Internet(None, get_json=self.fake_get).lookup("weather", "")

    def test_only_the_query_is_sent(self):
        self.net.lookup("weather", "Paris")
        self.assertIn("name=Paris", self.urls[0])
        self.assertIn("SesameBrain", internet.USER_AGENT)


# ---------------------------------------------------------------------------
# Copy me
# ---------------------------------------------------------------------------

class CopyMeTest(unittest.TestCase):
    def test_arm_elevation(self):
        shoulder, hip = (0.5, 0.4), (0.5, 0.8)
        self.assertAlmostEqual(copyme.arm_elevation(shoulder, (0.5, 0.7), hip), 0, places=3)
        self.assertAlmostEqual(copyme.arm_elevation(shoulder, (0.8, 0.4), hip), 90, places=3)
        self.assertAlmostEqual(copyme.arm_elevation(shoulder, (0.5, 0.1), hip), 180, places=3)
        # 4:3 picture: x is stretched before measuring
        self.assertAlmostEqual(copyme.arm_elevation(shoulder, (0.6, 0.5), hip, aspect=4 / 3),
                               math.degrees(math.atan2(0.1 * 4 / 3, 0.1)), places=3)

    def run_mapper(self, mapper, left, right, seconds, t0=0.0, step=0.033):
        t = t0
        out = None
        while t < t0 + seconds:
            out = mapper.update(left, right, t)
            t += step
        return out, t

    def test_arms_down_is_standing(self):
        angles, state = copyme.CopyMapper().update(5, 10, 0.0)
        self.assertEqual((angles, state), (copyme.STAND, "stand"))

    def test_one_arm_shifts_weight_then_lifts_the_mirrored_leg(self):
        m = copyme.CopyMapper(mirror=True)
        (angles, state), t = self.run_mapper(m, 0, 150, 0.2)  # person's RIGHT arm up
        self.assertEqual(state, "left")                       # robot's LEFT front leg
        self.assertEqual(angles["R1"], 100)                   # weight shifted...
        self.assertEqual(angles["L3"], 0)                     # ...but the paw still down
        (angles, state), t = self.run_mapper(m, 0, 150, 0.5, t)
        self.assertGreater(angles["L3"], 140)                 # now the paw follows the arm
        self.assertEqual(angles["R3"], 180)                   # other front foot planted
        self.assertTrue(within_safe_limits(angles))

    def test_no_mirror_and_right_leg(self):
        m = copyme.CopyMapper(mirror=False)
        (angles, state), _ = self.run_mapper(m, 0, 120, 1.0)
        self.assertEqual(state, "right")
        self.assertLess(angles["R3"], 70)  # R3 moves the other way: 180 - elevation
        self.assertEqual(angles["L1"], 80)
        self.assertTrue(within_safe_limits(angles))

    def test_both_arms_up_sits(self):
        m = copyme.CopyMapper()
        (angles, state), _ = self.run_mapper(m, 170, 170, 1.0)
        self.assertEqual(state, "both")
        self.assertEqual((angles["R2"], angles["L2"]), (20, 160))
        self.assertGreater(angles["L3"], 150)
        self.assertLess(angles["R3"], 30)
        self.assertTrue(within_safe_limits(angles))

    def test_hysteresis(self):
        m = copyme.CopyMapper()
        _, t = self.run_mapper(m, 0, 70, 1.0)
        (_, state), t = self.run_mapper(m, 0, 45, 1.0, t)  # between the thresholds
        self.assertEqual(state, "left")
        (_, state), t = self.run_mapper(m, 0, 20, 1.0, t)
        self.assertEqual(state, "stand")
        (_, state), t = self.run_mapper(m, 0, 45, 1.0, t)
        self.assertEqual(state, "stand")

    def test_person_leaves_robot_stands(self):
        m = copyme.CopyMapper()
        _, t = self.run_mapper(m, 170, 170, 1.0)
        (angles, state), _ = self.run_mapper(m, None, None, 1.5, t)
        self.assertEqual((angles, state), (copyme.STAND, "stand"))

    def test_all_outputs_safe(self):
        m = copyme.CopyMapper()
        t = 0.0
        for i in range(600):
            left = None if i % 97 == 0 else (i * 37) % 200 - 10
            right = (i * 53) % 190
            angles, _ = m.update(left, right, t)
            self.assertTrue(within_safe_limits(angles), angles)
            t += 0.033

    def test_landmarks_to_elevations(self):
        class P:
            def __init__(self, x, y, visibility=0.9):
                self.x, self.y, self.visibility = x, y, visibility
        lms = [P(0.5, 0.5)] * 33
        lms = list(lms)
        lms[copyme.L_SHOULDER], lms[copyme.L_WRIST], lms[copyme.L_HIP] = P(0.6, 0.4), P(0.6, 0.1), P(0.6, 0.8)
        lms[copyme.R_SHOULDER], lms[copyme.R_WRIST] = P(0.4, 0.4), P(0.4, 0.7, visibility=0.1)
        left, right = copyme.elevations_from_landmarks(lms, 1.0)
        self.assertAlmostEqual(left, 180, places=3)
        self.assertIsNone(right)  # wrist not visible


# ---------------------------------------------------------------------------
# Voice
# ---------------------------------------------------------------------------

class WakeWordTest(unittest.TestCase):
    def test_wake_word(self):
        from sesame_brain import voice
        self.assertEqual(voice.split_wake_word("Hey Sesame, do a dance!"), (True, "do a dance!"))
        self.assertEqual(voice.split_wake_word("Sezame wave"), (True, "wave"))
        self.assertEqual(voice.split_wake_word("Says me, bow."), (True, "bow."))
        self.assertEqual(voice.split_wake_word("Sesame."), (True, ""))
        self.assertEqual(voice.split_wake_word("I like sesame seeds on bread a lot"),
                         (False, "I like sesame seeds on bread a lot"))
        self.assertEqual(voice.split_wake_word("Robot, sit", "robot"), (True, "sit"))
        self.assertEqual(voice.split_wake_word("Okay sesame stop"), (True, "stop"))

    def test_stop_and_hallucinations(self):
        from sesame_brain import voice
        self.assertTrue(voice.is_stop("Stop!"))
        self.assertTrue(voice.is_stop("stop it."))
        self.assertFalse(voice.is_stop("don't stop dancing"))
        self.assertTrue(voice.is_hallucination(" Thank you."))
        self.assertFalse(voice.is_hallucination("Thank you Sesame, now dance"))


@unittest.skipIf(np is None, "numpy not installed (requirements-voice.txt)")
class SpeechDetectorTest(unittest.TestCase):
    def frames(self, seconds, level, rng):
        n = int(seconds * 1000 / 30)
        for _ in range(n):
            if level == 0:
                yield (rng.standard_normal(480) * 0.001).astype(np.float32)
            else:
                t = np.arange(480) / 16000
                yield (level * np.sin(2 * np.pi * 220 * t) + rng.standard_normal(480) * 0.001).astype(np.float32)

    def feed(self, det, chunks):
        out = []
        for frame in chunks:
            u = det.feed(frame)
            if u is not None:
                out.append(u)
        return out

    def test_finds_utterances_and_ignores_clicks(self):
        from sesame_brain import voice
        rng = np.random.default_rng(1)
        det = voice.SpeechDetector()
        audio = []
        audio += self.frames(1.0, 0, rng)      # silence
        audio += self.frames(0.06, 0.3, rng)   # a click: too short to start
        audio += self.frames(1.0, 0, rng)
        audio += self.frames(1.2, 0.2, rng)    # "do a dance"
        audio += self.frames(1.0, 0, rng)
        audio += self.frames(0.6, 0.1, rng)    # "please"
        audio += self.frames(1.0, 0, rng)
        utterances = self.feed(det, audio)
        self.assertEqual(len(utterances), 2)
        self.assertAlmostEqual(len(utterances[0]) / 16000, 1.2 + 0.3 + 0.8, delta=0.15)
        self.assertEqual(utterances[0].dtype, np.float32)

    def test_long_speech_is_cut(self):
        from sesame_brain import voice
        rng = np.random.default_rng(2)
        det = voice.SpeechDetector(max_utterance_s=2)
        utterances = self.feed(det, list(self.frames(1.0, 0, rng)) + list(self.frames(4.5, 0.2, rng))
                               + list(self.frames(1.0, 0, rng)))
        self.assertGreaterEqual(len(utterances), 2)
        self.assertTrue(all(len(u) <= 2 * 16000 for u in utterances))

    def test_noisy_room_raises_the_threshold(self):
        from sesame_brain import voice
        rng = np.random.default_rng(3)
        det = voice.SpeechDetector()
        self.feed(det, self.frames(2.0, 0, rng))
        noise = [(rng.standard_normal(480) * 0.02).astype(np.float32) for _ in range(300)]
        self.assertLessEqual(len(self.feed(det, noise)), 1)  # a fan switching on: at most one blip
        self.assertGreater(det.threshold, 0.04)
        self.assertFalse(det.in_speech)
        speech = list(self.frames(1.0, 0.3, rng)) + noise[:50]
        self.assertEqual(len(self.feed(det, speech)), 1)  # speech still heard over the fan

    def test_hands_free_listener(self):
        from sesame_brain import voice
        texts, stops = [], []
        lst = voice.HandsFreeListener(mic=None, transcriber=None, on_text=texts.append,
                                      on_stop=lambda: stops.append(1))
        lst.handle("what a nice day")          # not for Sesame
        lst.handle("Sesame, do a dance")
        lst.handle("and now a bow")            # follow-up while awake
        lst.awake_until = 0
        lst.handle("and a wave")               # asleep again
        lst.handle("Sesame")
        lst.handle("STOP!")
        self.assertEqual(texts, ["do a dance", "and now a bow", ""])
        self.assertEqual(stops, [1])

    def test_transcriber_filters_noise(self):
        from sesame_brain import voice

        class Seg:
            def __init__(self, text, nsp=0.1, lp=-0.3):
                self.text, self.no_speech_prob, self.avg_logprob = text, nsp, lp

        t = voice.Transcriber.__new__(voice.Transcriber)
        t.device = "cpu"
        t.model = mock.Mock()
        t.model.transcribe.return_value = ([Seg(" Sesame,"), Seg(" do a"), Seg(" ugh", 0.9, -1.5),
                                            Seg(" dance.")], None)
        self.assertEqual(t.transcribe(np.zeros(16000, np.float32)), "Sesame, do a dance.")
        kwargs = t.model.transcribe.call_args.kwargs
        self.assertEqual(kwargs["language"], "en")
        self.assertTrue(kwargs["vad_filter"])
        t.model.transcribe.return_value = ([Seg(" Thank you.")], None)
        self.assertEqual(t.transcribe(np.zeros(16000, np.float32)), "")


# ---------------------------------------------------------------------------
# The program
# ---------------------------------------------------------------------------

class FakeBrain(Brain):
    def __init__(self):
        super().__init__(ollama_url="http://127.0.0.1:9")
        self.designs = []

    def design_move(self, name, idea, existing_builtin=robot.POSE_COMMANDS):
        self.designs.append((name, idea))
        return poses.MoveDesign(poses.clean_name(name or "zoomies"), idea, "excited", 2,
                                [("dance_a", 200), ("dance_b", 200)])


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.robot = DryRunRobot(speedup=1000)
        self.brain = FakeBrain()
        self.session = Session(parse_args(["--dry-run", "--no-voice"]), self.robot, self.brain)
        self.session.voice_on = False

    def run_quiet(self, fn, *a):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("time.sleep"):
            fn(*a)
        return out.getvalue()

    def test_invented_move_is_saved_played_and_known(self):
        plan = llm.Plan("Here's my new move!", "excited",
                        [llm.Action("invent_move", name="Wiggle Time", idea="wiggle wiggle")])
        self.run_quiet(self.session.act_out, plan)
        self.assertEqual(self.brain.designs, [("Wiggle Time", "wiggle wiggle")])
        self.assertIn(("add_move", "wiggle_time"), self.robot.log)
        self.assertIn(("command", "wiggle_time"), self.robot.log)
        self.assertIn("wiggle_time", self.brain.commands())

    def test_forget(self):
        self.robot.custom["spin"] = {"name": "spin"}
        self.session.refresh_moves()
        out = self.run_quiet(self.session.handle_slash, "/forget spin")
        self.assertIn("Forgot 'spin'", out)
        self.assertNotIn("spin", self.brain.commands())
        out = self.run_quiet(self.session.handle_slash, "/forget dance")
        self.assertIn("Only learned moves", out)

    def test_memory_full(self):
        for i in range(16):
            self.robot.custom[f"m{i}"] = {"name": f"m{i}"}
        out = self.run_quiet(self.session.invent, "new one", "idea")
        self.assertIn("memory is full", out)

    def test_internet_toggle(self):
        self.assertIsNone(self.brain.internet)
        out = self.run_quiet(self.session.handle_slash, "/internet on")
        self.assertIsNotNone(self.brain.internet)
        self.assertIn("ON", out)
        self.run_quiet(self.session.handle_slash, "/internet off")
        self.assertIsNone(self.brain.internet)

    def test_spoken_stop_cancels_remaining_actions(self):
        plan = llm.Plan("", "happy", [llm.Action("dance"), llm.Action("wave")])
        original = self.robot.command

        def command(name):
            original(name)
            if name == "dance":
                self.session.emergency_stop()  # heard "stop" while dancing
        self.robot.command = command
        self.run_quiet(self.session.act_out, plan)
        self.assertEqual([e for e in self.robot.log if e[0] == "command"],
                         [("command", "dance"), ("command", "stop")])


# ---------------------------------------------------------------------------
# Jokes, riddles, songs, stories and the safety net
# ---------------------------------------------------------------------------

class JokeBookTest(unittest.TestCase):
    def test_everything_in_the_book_is_kid_safe(self):
        for q, a in jokes.JOKES + jokes.RIDDLES:
            self.assertTrue(safety.is_kid_safe(q, a), (q, a))

    def test_offers_without_repeats_until_used_up(self):
        import random
        book = jokes.JokeBook(rng=random.Random(1))
        seen = set()
        for _ in range(len(jokes.JOKES) // 3):
            for q, a in book.offer("joke", 3):
                self.assertTrue(book.mark_told("joke", q, a))
                self.assertNotIn(q, seen)
                seen.add(q)
        self.assertEqual(len(book.offer("joke", 3)), 3)  # starts again when used up

    def test_mark_told_tolerates_small_changes(self):
        book = jokes.JokeBook()
        self.assertTrue(book.mark_told("joke", "Hey! Why are robots NEVER scared??", "They have nerves of steel!!"))
        self.assertFalse(book.mark_told("joke", "Why is the sky blue?", "Because it is sad."))


class SafetyTest(unittest.TestCase):
    def test_blocks_rude_and_grown_up_words(self):
        for text in ("You are STUPID", "shut   up", "a glass of wine", "Damn!", "guns are fun"):
            self.assertFalse(safety.is_kid_safe(text), text)

    def test_no_false_alarms(self):
        for text in ("Let's play dead!", "My class is fun", "A killer whale is big",
                     "The ugly duckling", "A shooting star", "Warm socks", "Dumbbells are heavy",
                     "I love Scunthorpe"):
            self.assertTrue(safety.is_kid_safe(text), text)

    def test_extra_words(self):
        with mock.patch.object(safety, "EXTRA_WORDS", ["broccoli"]):
            self.assertFalse(safety.is_kid_safe("I love broccoli"))
        self.assertTrue(safety.is_kid_safe("I love broccoli"))


class KindsTest(unittest.TestCase):
    def test_joke(self):
        plan = parse_plan(json.dumps({"kind": "joke", "say": "Why did the robot go on holiday?",
                                      "punchline": "To recharge!", "emotion": "happy", "actions": []}))
        self.assertEqual((plan.kind, plan.punchline), ("joke", "To recharge!"))
        plan = parse_plan(json.dumps({"kind": "joke", "say": "Hmm.", "emotion": "happy", "actions": []}))
        self.assertEqual(plan.kind, "chat")  # no punchline: nothing to deliver

    def test_song_limits(self):
        plan = parse_plan(json.dumps({"kind": "song", "say": "A song!", "tune": "disco",
                                      "lyrics": ["la " * 100, "", "two"] + ["more"] * 20,
                                      "emotion": "happy", "actions": [{"command": "dance"}]}))
        self.assertEqual(plan.kind, "song")
        self.assertEqual(plan.tune, "happy")
        self.assertEqual(len(plan.lyrics), llm.MAX_LYRIC_LINES)
        self.assertLessEqual(len(plan.lyrics[0]), llm.MAX_LYRIC_CHARS)
        self.assertEqual(plan.lyrics[1], "two")

    def test_story_may_be_longer(self):
        long = "word " * 200
        self.assertEqual(len(parse_plan(json.dumps({"kind": "story", "say": long})).say), llm.MAX_STORY_CHARS)
        self.assertEqual(len(parse_plan(json.dumps({"kind": "chat", "say": long})).say), llm.MAX_SAY_CHARS)

    def test_unsafe_reply_is_replaced(self):
        for bad in ({"say": "You are stupid"}, {"kind": "joke", "say": "Why?", "punchline": "Because idiot"},
                    {"kind": "song", "say": "Song!", "lyrics": ["la la", "drink some beer"]}):
            plan = parse_plan(json.dumps(dict(bad, emotion="happy", actions=[{"command": "dance"}])))
            self.assertTrue(plan.filtered, bad)
            self.assertIn(plan.say, safety.FALLBACKS)
            self.assertEqual(plan.actions, [])
            self.assertTrue(safety.is_kid_safe(plan.to_json()))


class FunBrainTest(BrainTest):
    def test_jokes_offered_and_crossed_off(self):
        import random
        brain = self.brain(jokebook=jokes.JokeBook(rng=random.Random(3)))
        offered = brain.jokebook.offer("joke", 3)
        brain.jokebook = jokes.JokeBook(rng=random.Random(3))  # same draw again for the prompt
        prompt = brain.system_prompt()
        q, a = offered[0]
        self.assertIn(f"- {q} / {a}", prompt)
        self.server.httpd.replies = [{"kind": "joke", "say": q, "punchline": a, "emotion": "happy", "actions": []}]
        plan = brain.ask("tell me a joke")
        self.assertEqual(plan.kind, "joke")
        self.assertEqual(len(brain.jokebook.told["joke"]), 1)
        req = self.server.httpd.requests[-1]
        self.assertEqual(req["options"]["num_ctx"], llm.CONTEXT_TOKENS)
        self.assertIn("kind", req["format"]["required"])
        self.assertIn("about 7 years old", req["messages"][0]["content"])

    def test_history_keeps_checked_reply_only(self):
        brain = self.brain()
        self.server.httpd.replies = [{"say": "You are stupid", "emotion": "happy", "actions": []}]
        plan = brain.ask("hello")
        self.assertTrue(plan.filtered)
        self.assertNotIn("stupid", brain.history[-1]["content"])

    def test_riddle_answer_stays_in_history_for_the_next_turn(self):
        brain = self.brain()
        self.server.httpd.replies = [{"kind": "riddle", "say": "What has hands but can't clap?",
                                      "punchline": "A clock!", "emotion": "thinking", "actions": []}]
        brain.ask("riddle please")
        brain.ask("a clock?")
        self.assertIn("A clock!", self.server.httpd.requests[-1]["messages"][-2]["content"])


class SingingTest(unittest.TestCase):
    def test_song_xml(self):
        xml = speech.song_xml(["Robots <3 & dance", "la la"], "silly")
        self.assertIn("&lt;3", xml)
        self.assertIn("&amp;", xml)
        self.assertNotIn("<3", xml)
        self.assertEqual(xml.count("<pitch "), 6)  # one note per word
        self.assertEqual(xml.count("<silence "), 2)
        self.assertIn('absspeed="2"', xml)
        self.assertIn("<pitch", speech.song_xml(["x"], "unknown tune"))

    def test_jingles_are_valid_wav(self):
        for name, seconds in (("song_intro", 0.52), ("song_outro", 0.89), ("rimshot", 0.93)):
            with wave.open(io.BytesIO(speech.jingle(name))) as w:
                self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, speech.RATE))
                self.assertAlmostEqual(w.getnframes() / speech.RATE, seconds, delta=0.02)

    def test_sing_passes_lyrics_as_data(self):
        with mock.patch.object(speech.sys, "platform", "win32"), \
             mock.patch.object(speech.subprocess, "run") as run:
            speech.sing(["'); Remove-Item C:\\ ; ('"], "happy", voice="Microsoft Zira Desktop")
        args, kwargs = run.call_args
        self.assertNotIn("Remove-Item", " ".join(args[0]))
        self.assertIn("Remove-Item", kwargs["env"]["SESAME_SAY"])
        self.assertIn("SAPI.SpVoice", args[0][-1])


class FunSessionTest(unittest.TestCase):
    def setUp(self):
        self.robot = DryRunRobot(speedup=1000)
        self.session = Session(parse_args(["--dry-run"]), self.robot, FakeBrain())
        self.session.voice_on = True
        self.calls = []
        for name in ("speak", "sing", "play_sound", "laugh"):
            patcher = mock.patch.object(speech, name, side_effect=lambda *a, n=name, **k: self.calls.append((n, a[0] if a else "")))
            patcher.start()
            self.addCleanup(patcher.stop)

    def act(self, plan):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("time.sleep"):
            self.session.act_out(plan)
        return out.getvalue()

    def test_joke_timing(self):
        with mock.patch.object(self.session, "wait") as wait:
            self.act(llm.Plan("Why are robots never scared?", "happy", kind="joke",
                              punchline="Nerves of steel!"))
        wait.assert_called_with(1.2)
        self.assertEqual(self.calls[0], ("speak", "Why are robots never scared?"))
        self.assertEqual(self.calls[1], ("speak", "Nerves of steel!"))
        self.assertEqual(self.calls[2], ("play_sound", "rimshot"))
        faces = [e[1] for e in self.robot.log if e[0] == "face"]
        self.assertEqual(faces[:3], ["talk_happy", "thinking", "talk_excited"])

    def test_riddle_answer_is_not_said(self):
        out = self.act(llm.Plan("What has hands but can't clap?", "thinking", kind="riddle",
                                punchline="A clock!"))
        self.assertNotIn("clock", out.lower())
        self.assertEqual(self.calls, [("speak", "What has hands but can't clap?")])

    def test_song_dances_while_singing_then_walks(self):
        plan = llm.Plan("A song about socks!", "excited", kind="song", tune="silly",
                        lyrics=["Socks on my feet", "Socks are so neat"],
                        actions=[llm.Action("dance"), llm.Action("forward", 1.0)])
        self.act(plan)
        self.assertEqual([c[0] for c in self.calls], ["speak", "play_sound", "sing", "play_sound"])
        self.assertEqual(self.calls[2][1], ["Socks on my feet", "Socks are so neat"])
        log = [e[:2] for e in self.robot.log if e[0] in ("command", "walk")]
        self.assertIn(("command", "dance"), log)
        self.assertEqual(log[-1][0], "walk")  # walking only after the song


# ---------------------------------------------------------------------------
# The robot's speaker
# ---------------------------------------------------------------------------

def make_wav(seconds: float, rate: int = 22050) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * int(seconds * rate))
    return buf.getvalue()


class FakeAudioPort:
    """Plays the part of the robot's audio port (TCP 8081): receives a WAV and
    reports "playing" in /api/status until it has all arrived."""

    def __init__(self, state):
        import socket
        self.state = state
        self.received = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(2)
        self.port = self.sock.getsockname()[1]
        state["audio_port"] = self.port
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.state["playing"] = True
            data = b""
            with conn:
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
            self.received.append(data)
            self.state["playing"] = False

    def close(self):
        import socket
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class RobotSpeakerTest(FakeRobotFixture):
    """Streaming sound to the robot (uses the fake robot from RobotClientTest)."""

    def setUp(self):
        super().setUp()
        self.audio = FakeAudioPort(self.state)

    def tearDown(self):
        self.audio.close()
        super().tearDown()

    def test_wav_is_streamed_and_waited_for(self):
        self.assertEqual(self.robot.speaker_info()["port"], self.audio.port)
        data = make_wav(0.3)
        start = time.monotonic()
        self.robot.play_wav(data)
        self.assertEqual(self.audio.received, [data])
        self.assertFalse(self.state["playing"])
        self.assertLess(time.monotonic() - start, 3.0)

    def test_stop_while_talking(self):
        stop = threading.Event()
        stop.set()
        self.robot.play_wav(make_wav(5.0), stop)
        self.assertEqual(self.state.get("audio_stops"), 1)

    def test_no_speaker(self):
        del self.state["audio_port"]
        self.assertIsNone(self.robot.speaker_info())

    def test_audio_port_closed(self):
        self.audio.close()
        with self.assertRaises(RobotError):
            self.robot.play_wav(make_wav(0.1))


class RobotClipsHttpTest(FakeRobotFixture):
    """Clips and noises kept on the robot, through the HTTP API."""

    def test_upload_list_play_delete(self):
        data = make_wav(0.5, rate=11025)
        r = self.robot.upload_clip("wave", data)
        self.assertEqual((r["name"], r["seconds"]), ("wave", 0.5))
        self.assertEqual(self.state["clips"]["wave"], data)  # arrived byte for byte
        info = self.robot.sounds()
        self.assertEqual(info["clips"], [{"name": "wave", "bytes": len(data)}])
        self.robot.play_sound("wave")
        self.robot.play_sound("happy")
        self.assertEqual(self.state["sounds_played"], ["wave", "happy"])
        with self.assertRaises(RobotError) as e:
            self.robot.play_sound("nope")
        self.assertEqual(e.exception.code, 404)
        self.robot.delete_clip("wave")
        self.assertEqual(self.state["clips"], {})

    def test_bad_names_are_refused_here(self):
        with self.assertRaises(RobotError):
            self.robot.upload_clip("../evil", make_wav(0.1))
        self.assertNotIn("clips", self.state)

    def test_tone_with_slides(self):
        self.robot.tone([(440, 100), (440, 300, 1760)])
        self.assertEqual(self.state["posts"][-1], ("/api/audio/tone", {"notes": [[440, 100], [440, 300, 1760]]}))


class RobotClipsHttpLegacyTest(FakeRobotFixture):
    legacy = True

    def test_old_firmware(self):
        with self.assertRaises(RobotError) as e:
            self.robot.sounds()
        self.assertEqual(e.exception.code, 404)


def make_voice_wav(seconds: float, rate: int = 22050, channels: int = 1, lead: float = 0.3,
                   level: int = 6000) -> bytes:
    """A 'voice' (a 300 Hz tone) with silence before and after."""
    import struct
    frames = []
    quiet = [0] * int(lead * rate)
    tone = [int(level * math.sin(2 * math.pi * 300 * i / rate)) for i in range(int(seconds * rate))]
    for v in quiet + tone + quiet:
        frames.append(struct.pack("<" + "h" * channels, *([v] * channels)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(frames))
    return buf.getvalue()


class ClipConversionTest(unittest.TestCase):
    def read(self, data):
        with wave.open(io.BytesIO(data)) as w:
            import array
            pcm = array.array("h")
            pcm.frombytes(w.readframes(w.getnframes()))
            return w.getnchannels(), w.getframerate(), pcm

    def test_small_mono_trimmed_and_louder(self):
        clip = speech.to_clip(make_voice_wav(1.0, channels=2))
        channels, rate, pcm = self.read(clip)
        self.assertEqual((channels, rate), (1, speech.CLIP_RATE))
        # 0.3 s of silence on each side trimmed to 40 ms.
        self.assertAlmostEqual(len(pcm) / rate, 1.08, delta=0.02)
        self.assertGreater(max(pcm), 20000)  # 6000 was too quiet for a small speaker
        self.assertLess(abs(pcm[0]), 50)     # faded in: no click
        self.assertLess(len(clip), len(make_voice_wav(1.0, channels=2)) / 4)

    def test_limits(self):
        self.assertIsNone(speech.to_clip(None))
        self.assertIsNone(speech.to_clip(b"junk"))
        self.assertIsNone(speech.to_clip(make_voice_wav(0.5, level=100)))  # only silence
        _, rate, pcm = self.read(speech.to_clip(make_voice_wav(20.0, lead=0), max_seconds=3))
        self.assertAlmostEqual(len(pcm) / rate, 3.0, delta=0.01)
        quiet_boost = max(self.read(speech.to_clip(make_voice_wav(0.5, level=1000)))[2])
        self.assertLessEqual(quiet_boost, 4100)  # at most 4x louder (no blasting hiss)

    def test_silence(self):
        self.assertAlmostEqual(robot.wav_seconds(speech.silence(500)), 0.5, places=2)


class ClipInstallTest(unittest.TestCase):
    def setUp(self):
        self.bot = DryRunRobot()
        self.bot.speaker = True
        self.logs = []

    def fake_render(self, clip, voice=None):
        return b"x" * 20_000

    def test_install_starter_set(self):
        from sesame_brain import clips
        saved, skipped = clips.install(self.bot, voice="v", log=self.logs.append, render=self.fake_render)
        self.assertEqual(saved, [c.name for c in clips.STARTER_CLIPS])
        self.assertEqual(skipped, [])
        self.assertEqual(set(self.bot.clips), set(saved))
        # Every clip a move can trigger is named after a real move.
        for c in clips.STARTER_CLIPS:
            self.assertRegex(c.name, MOVE_NAME)
        moves = {c.name for c in clips.STARTER_CLIPS} & set(robot.COMMANDS)
        self.assertEqual(moves, set(robot.POSE_COMMANDS))

    def test_stops_when_the_robot_is_full(self):
        from sesame_brain import clips
        self.bot.storage_total = 40_000 + clips.RESERVE_BYTES + 50_000  # room for 2 clips
        saved, skipped = clips.install(self.bot, log=self.logs.append, render=self.fake_render)
        self.assertEqual(saved, ["boot", "wave"])  # most important first
        self.assertEqual(len(skipped), len(clips.STARTER_CLIPS) - 2)
        # Installing again replaces them in their own space.
        saved2, _ = clips.install(self.bot, log=self.logs.append, render=self.fake_render)
        self.assertEqual(saved2, ["boot", "wave"])

    def test_storage_full_on_the_robot(self):
        from sesame_brain import clips
        with mock.patch.object(self.bot, "upload_clip",
                               side_effect=RobotError("robot answered 507: storage full", 507)):
            saved, skipped = clips.install(self.bot, log=self.logs.append, render=self.fake_render)
        self.assertEqual(saved, [])
        self.assertEqual(len(skipped), len(clips.STARTER_CLIPS))

    def test_no_voice_on_this_pc(self):
        from sesame_brain import clips
        saved, skipped = clips.install(self.bot, log=self.logs.append, render=lambda c, v=None: None)
        self.assertEqual(saved, [])
        self.assertIn("Could not record", self.logs[0])

    def test_jokes_have_a_pause(self):
        from sesame_brain import clips
        with mock.patch.object(speech, "render_speech", side_effect=lambda t, v=None: make_voice_wav(1.0)):
            data = clips.render_clip(clips.Clip("joke9", "Why?", punchline="Because!"))
        self.assertAlmostEqual(robot.wav_seconds(data), 1.08 + 1.2 + 1.08, delta=0.05)

    def test_slash_commands(self):
        session = Session(parse_args(["--dry-run"]), self.bot, FakeBrain())
        with mock.patch.object(speech, "render_speech", side_effect=lambda t, v=None: make_voice_wav(0.5)), \
             redirect_stdout(io.StringIO()) as out:
            session.handle_slash("/clip Wave Hello Emma!")
            session.handle_slash("/clip bad/name hi")
            session.handle_slash("/sound giggle")
            session.handle_slash("/clips")
            session.handle_slash("/clip delete wave")
        self.assertIn(("upload_clip", "wave", mock.ANY), self.bot.log)
        self.assertIn(("play_sound", "wave"), self.bot.log)   # plays it back once saved
        self.assertIn(("play_sound", "giggle"), self.bot.log)
        self.assertIn(("delete_clip", "wave"), self.bot.log)
        self.assertIn("Clips on the robot: wave", out.getvalue())
        self.assertIn("clip names are", out.getvalue())

    def test_install_clips_option(self):
        from sesame_brain.__main__ import main
        with mock.patch.object(speech, "render_speech", side_effect=lambda t, v=None: make_voice_wav(0.3)), \
             mock.patch.object(speech, "render_laugh", side_effect=lambda v=None: make_voice_wav(0.3)), \
             mock.patch("sesame_brain.__main__.DryRunRobot", return_value=self.bot), \
             redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["--dry-run", "--install-clips"]), 0)
        self.assertIn("Saved 22 clips", out.getvalue())
        self.assertEqual(len(self.bot.clips), 22)


# ---------------------------------------------------------------------------
# The robot's eyes and ears (firmware/sesame-head), faked on local ports
# ---------------------------------------------------------------------------

class FakeHeadHandler(BaseHTTPRequestHandler):
    extra: dict = {}

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/status":
            data = json.dumps({"head": True, "firmware": "1.0", "mic": True, "micLevel": 3,
                               **self.extra}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()


class FakeHead:
    """Status on HTTP, the microphone and camera on raw TCP ports, like the firmware."""

    def __init__(self, key="", mic_bytes=None, frames=None, mic_close_after=None):
        import socket
        self.key = key
        self.mic_bytes = mic_bytes or b""
        self.mic_close_after = mic_close_after
        self.frames = frames or []
        self.mic_connections = 0
        self.requests = []
        self.http = FakeServer(FakeHeadHandler)
        self.socks = []
        self.ports = {}
        for name, fn in (("mic", self.serve_mic), ("camera", self.serve_camera)):
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            sock.listen(4)
            self.socks.append(sock)
            self.ports[name] = sock.getsockname()[1]
            threading.Thread(target=self.accept_loop, args=(sock, fn), daemon=True).start()

    def head(self, key=None):
        from sesame_brain.head import Head
        return Head("127.0.0.1", self.key if key is None else key,
                    http_port=self.http.httpd.server_address[1],
                    mic_port=self.ports["mic"], camera_port=self.ports["camera"])

    def accept_loop(self, sock, fn):
        while True:
            try:
                conn, _ = sock.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(conn, fn), daemon=True).start()

    def handle(self, conn, fn):
        with conn:
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(1024)
                if not chunk:
                    return
                data += chunk
            line = data.split(b"\r\n", 1)[0].decode()
            self.requests.append(line)
            if self.key and f"key={self.key}" not in line:
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\nwrong key (HEAD_KEY)\n")
                return
            try:
                fn(conn)
            except OSError:
                pass

    def serve_mic(self, conn):
        self.mic_connections += 1
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n\r\n")
        data = self.mic_bytes if self.mic_close_after is None else self.mic_bytes[:self.mic_close_after]
        for i in range(0, len(data), 1000):  # odd sizes: frames split across reads
            conn.sendall(data[i:i + 1000])
            time.sleep(0.002)
        if self.mic_close_after is None:
            time.sleep(5)

    def serve_camera(self, conn):
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n")
        for jpeg in self.frames:
            conn.sendall(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpeg)
                         + jpeg + b"\r\n")
            time.sleep(0.02)
        time.sleep(1)

    def close(self):
        import socket
        self.http.close()
        for sock in self.socks:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()


def pcm(values) -> bytes:
    import struct
    return struct.pack("<%dh" % len(values), *values)


class HeadTest(unittest.TestCase):
    def setUp(self):
        self.fakes = []

    def tearDown(self):
        for f in self.fakes:
            f.close()

    def fake(self, **kw):
        f = FakeHead(**kw)
        self.fakes.append(f)
        return f

    def test_status_and_find(self):
        from sesame_brain import head
        fake = self.fake()
        self.assertTrue(fake.head().status()["head"])
        with self.assertRaises(head.HeadError):
            head.Head("127.0.0.1", http_port=1, timeout=0.5).status()
        self.assertIn("key=s3cret", head.Head("x", "s3cret").stream_url())
        self.assertNotIn("key", head.Head("x").stream_url())
        self.assertEqual(head.Head("http://192.168.1.9/").host, "192.168.1.9")

    @unittest.skipIf(np is None, "needs numpy (requirements-voice.txt)")
    def test_microphone_frames(self):
        from sesame_brain import head
        values = [(i * 37) % 2000 - 1000 for i in range(480 * 10)]
        fake = self.fake(mic_bytes=pcm(values))
        mic = head.NetworkMicrophone(fake.head(), log=lambda *_: None)
        mic.start()
        try:
            frames = [mic.read(timeout=3) for _ in range(10)]
        finally:
            mic.stop()
        self.assertTrue(all(f is not None and len(f) == 480 for f in frames))
        got = np.concatenate(frames)
        self.assertTrue(np.allclose(got, np.array(values, dtype=np.float32) / 32768.0))

    @unittest.skipIf(np is None, "needs numpy (requirements-voice.txt)")
    def test_microphone_pause_and_reconnect(self):
        from sesame_brain import head
        fake = self.fake(mic_bytes=pcm([100] * 480 * 4), mic_close_after=480 * 2 * 2)
        logs = []
        mic = head.NetworkMicrophone(fake.head(), log=logs.append, retry_s=0.05)
        mic.pause()
        mic.start()
        try:
            time.sleep(0.3)
            self.assertIsNone(mic.read(timeout=0.1))  # paused: the robot is talking
            with mock.patch.object(head, "RESUME_DISCARD_S", 0.0):
                mic.resume()
            self.assertIsNotNone(mic.read(timeout=3))
            deadline = time.monotonic() + 5
            while fake.mic_connections < 2 and time.monotonic() < deadline:
                time.sleep(0.05)
        finally:
            mic.stop()
        self.assertGreaterEqual(fake.mic_connections, 2)  # the robot went away and came back
        self.assertTrue(any("lost the robot's microphone" in m for m in logs))

    @unittest.skipIf(np is None, "needs numpy (requirements-voice.txt)")
    def test_microphone_wrong_key(self):
        from sesame_brain import head
        fake = self.fake(key="right")
        logs = []
        mic = head.NetworkMicrophone(fake.head(key="wrong"), log=logs.append, retry_s=0.05)
        mic.start()
        time.sleep(0.5)
        mic.stop()
        self.assertTrue(any("403" in m and "HEAD_KEY" in m for m in logs))

    def test_camera_stream(self):
        from sesame_brain import head
        frames = [b"\xff\xd8one\xff\xd9", b"\xff\xd8two\r\n\r\n--frame\xff\xd9", b"\xff\xd8three\xff\xd9"]
        fake = self.fake(frames=frames, key="k1")
        cam = head.CameraStream(fake.head().stream_url())
        try:
            self.assertTrue(cam.isOpened())
            time.sleep(0.3)
            self.assertEqual(cam.read_jpeg(), frames[-1])  # always the newest picture
            self.assertIsNone(cam.read_jpeg(timeout=0.1))   # nothing new yet
        finally:
            cam.release()
        self.assertIn("GET /stream?key=k1", fake.requests[-1])

    def test_camera_turned_the_right_way(self):
        from sesame_brain import head
        fake = self.fake(frames=[b"\xff\xd8pic\xff\xd9"])
        h = fake.head()
        h.status()
        self.assertEqual(h.rotate, 0)
        with mock.patch.object(FakeHeadHandler, "extra", {"rotate": 90}):
            h.status()
        self.assertEqual(h.rotate, 90)
        with mock.patch.object(FakeHeadHandler, "extra", {"rotate": 45}):
            h.status()
        self.assertEqual(h.rotate, 0)  # not a quarter turn: ignored

        cv2 = mock.Mock()
        cv2.imdecode.return_value = "upright"
        cv2.rotate.return_value = "turned"
        cam = head.CameraStream(h.stream_url(), cv2, rotate=90)
        try:
            ok, image = cam.read()
        finally:
            cam.release()
        self.assertTrue(ok)
        self.assertEqual(image, "turned")
        cv2.rotate.assert_called_once_with("upright", cv2.ROTATE_90_CLOCKWISE)

        session = Session(parse_args(["--dry-run"]), DryRunRobot(), FakeBrain())
        h.rotate = 90
        session.head = h
        with mock.patch("sesame_brain.copyme.run_copy_me") as run:
            session.copy_me(10)
        self.assertEqual(run.call_args.kwargs["rotate"], 90)

    def test_camera_refused(self):
        from sesame_brain import copyme, head
        fake = self.fake(key="right")
        cam = head.CameraStream(fake.head(key="wrong").stream_url())
        self.assertFalse(cam.isOpened())
        self.assertIn("403", str(cam.error))
        with self.assertRaises(copyme.CopyMeError):
            copyme.open_camera(mock.Mock(), fake.head(key="wrong").stream_url())

    def test_copy_me_uses_the_robots_camera(self):
        fake = self.fake()
        session = Session(parse_args(["--dry-run"]), DryRunRobot(), FakeBrain())
        session.head = fake.head()
        with mock.patch("sesame_brain.copyme.run_copy_me") as run:
            session.copy_me(10)
        self.assertTrue(run.call_args.kwargs["camera"].startswith("http://127.0.0.1:"))
        session = Session(parse_args(["--dry-run", "--camera", "1"]), DryRunRobot(), FakeBrain())
        session.head = fake.head()
        with mock.patch("sesame_brain.copyme.run_copy_me") as run:
            session.copy_me(10)
        self.assertEqual(run.call_args.kwargs["camera"], "1")  # a PC webcam when asked for

    def test_cant_see_is_said_out_loud(self):
        from sesame_brain import copyme
        session = Session(parse_args(["--dry-run"]), DryRunRobot(), FakeBrain())
        with mock.patch("sesame_brain.copyme.run_copy_me", side_effect=copyme.CopyMeError("no camera")), \
             mock.patch.object(session, "say") as say, redirect_stdout(io.StringIO()):
            session.copy_me(10)
        say.assert_called_once()

    @unittest.skipIf(np is None, "needs numpy (requirements-voice.txt)")
    def test_listening_uses_the_robots_microphone(self):
        from sesame_brain import head, voice
        fake = self.fake()
        session = Session(parse_args(["--dry-run", "--listen"]), DryRunRobot(), FakeBrain())
        session.head = fake.head()
        with mock.patch.object(voice, "Transcriber") as tr, redirect_stdout(io.StringIO()):
            tr.return_value.device = "cpu"
            self.assertTrue(session.start_voice())
        try:
            self.assertIsInstance(session.mic, head.NetworkMicrophone)
        finally:
            session.listener.stop()
            session.mic.stop()


class UnattendedTest(unittest.TestCase):
    """The PC is in another room: Sesame Brain waits for the robot and finds its head."""

    def test_waits_for_the_robot(self):
        from sesame_brain.__main__ import connect_robot
        args = parse_args(["--wait-for-robot", "--robot", "127.0.0.1:1"])
        calls = []
        with mock.patch.object(Robot, "status",
                               side_effect=[RobotError("off"), RobotError("off"), {"firmware": "2.2"}]), \
             redirect_stdout(io.StringIO()) as out:
            bot = connect_robot(args, sleep=calls.append)
        self.assertIsInstance(bot, Robot)
        self.assertEqual(len(calls), 2)
        self.assertEqual(out.getvalue().count("Waiting for the robot"), 1)

    def test_without_waiting_it_starts_without_robot(self):
        from sesame_brain.__main__ import connect_robot
        with mock.patch.object(Robot, "status", side_effect=RobotError("off")), redirect_stdout(io.StringIO()):
            self.assertIsInstance(connect_robot(parse_args(["--robot", "127.0.0.1:1"])), DryRunRobot)

    def test_connect_head(self):
        from sesame_brain.__main__ import connect_head
        fake = FakeHead()
        try:
            with redirect_stdout(io.StringIO()):
                self.assertIsNone(connect_head(parse_args(["--head", "none"]), Robot("x")))
                self.assertIsNone(connect_head(parse_args([]), DryRunRobot()))  # no robot, no head
                with mock.patch("sesame_brain.__main__.find_head", return_value=fake.head()) as find:
                    self.assertIsNotNone(connect_head(parse_args(["--head-key", "k"]), Robot("x")))
                self.assertEqual(find.call_args.args[:2], ("sesame-head.local", "k"))
        finally:
            fake.close()


class RenderTest(unittest.TestCase):
    def fake_powershell(self, args, env=None, **kw):
        self.scripts.append(args[-1])
        self.texts.append(env["SESAME_SAY"])
        with open(env["SESAME_OUT"], "wb") as f:
            f.write(make_wav(0.5))

    def setUp(self):
        self.scripts, self.texts = [], []

    def test_windows_rendering_passes_text_as_data(self):
        evil = "'); Remove-Item C:\\ ; ('"
        with mock.patch.object(speech.sys, "platform", "win32"), \
             mock.patch.object(speech.subprocess, "run", side_effect=self.fake_powershell):
            speech_wav = speech.render_speech(evil, "Microsoft Zira Desktop")
            song_wav = speech.render_song(["la la " + evil], "march")
            laugh_wav = speech.render_laugh()
        self.assertAlmostEqual(robot.wav_seconds(speech_wav), 0.5, places=2)
        # The song comes with its jingles, joined into one sound.
        self.assertAlmostEqual(robot.wav_seconds(song_wav), 0.5 + 0.52 + 0.89, delta=0.05)
        self.assertGreater(robot.wav_seconds(laugh_wav), 0.4)
        self.assertTrue(all("Remove-Item" not in sc for sc in self.scripts))
        self.assertIn("SetOutputToWaveFile", self.scripts[0])
        self.assertIn("SpFileStream", self.scripts[1])
        self.assertIn("&lt;", speech.song_xml(["<"]))

    def test_nothing_to_render_with(self):
        with mock.patch.object(speech.sys, "platform", "linux"), \
             mock.patch.object(speech.shutil, "which", return_value=None):
            self.assertIsNone(speech.render_speech("hello"))
            self.assertIsNone(speech.render_song(["hello"]))

    def test_concat_skips_other_formats(self):
        joined = speech.concat_wavs([make_wav(0.2), None, make_wav(0.2, rate=16000), b"junk", make_wav(0.3)])
        self.assertAlmostEqual(robot.wav_seconds(joined), 0.5, places=2)
        self.assertIsNone(speech.concat_wavs([None, b"junk"]))


class RobotSpeakerOutputTest(unittest.TestCase):
    def setUp(self):
        self.bot = DryRunRobot(speedup=1000)
        self.bot.speaker = True
        self.pc = mock.Mock()
        self.out = speech.RobotSpeaker(self.bot, fallback=self.pc, log=lambda *_: None)

    def test_speech_goes_to_the_robot(self):
        with mock.patch.object(speech, "render_speech", return_value=make_wav(1.0)), \
             redirect_stdout(io.StringIO()):
            self.out.speak("Hello!")
        self.assertEqual(self.bot.log, [("play_wav", 1.0)])
        self.pc.speak.assert_not_called()

    def test_jingles_go_to_the_robot(self):
        with redirect_stdout(io.StringIO()):
            self.out.sound("rimshot")
        self.assertEqual(self.bot.log[0][0], "play_wav")

    def test_falls_back_to_pc(self):
        with mock.patch.object(speech, "render_speech", return_value=None):
            self.out.speak("Hello!")
        self.pc.speak.assert_called_once_with("Hello!")
        with mock.patch.object(speech, "render_speech", return_value=make_wav(0.1)), \
             mock.patch.object(self.bot, "play_wav", side_effect=RobotError("robot unplugged")):
            self.out.speak("Again")
        self.pc.speak.assert_called_with("Again")

    def test_choose_output(self):
        from sesame_brain.__main__ import choose_output
        with redirect_stdout(io.StringIO()) as out:
            self.assertIsInstance(choose_output(parse_args([]), self.bot, None), speech.RobotSpeaker)
            self.assertIsInstance(choose_output(parse_args(["--speaker", "pc"]), self.bot, None), speech.PcSpeaker)
            self.bot.speaker = False
            self.assertIsInstance(choose_output(parse_args(["--speaker", "robot"]), self.bot, None), speech.PcSpeaker)
        self.assertIn("has no speaker", out.getvalue())

    def test_joke_on_the_robot_speaker(self):
        session = Session(parse_args(["--dry-run"]), self.bot, FakeBrain())
        session.voice_on = True
        session.out = self.out
        with mock.patch.object(speech, "render_speech", return_value=make_wav(0.5)), \
             mock.patch.object(speech, "render_laugh", return_value=make_wav(0.5)), \
             mock.patch("random.random", return_value=0.0), \
             mock.patch.object(session, "wait"), redirect_stdout(io.StringIO()):
            session.act_out(llm.Plan("Why?", "happy", kind="joke", punchline="Because!"))
        plays = [e for e in self.bot.log if e[0] == "play_wav"]
        self.assertEqual(len(plays), 4)  # set-up, punchline, drum, giggle


class SpeechTest(unittest.TestCase):
    def test_text_is_passed_by_environment_not_script(self):
        evil = "hi'); Remove-Item C:\\ -Recurse; ('"
        with mock.patch.object(speech.sys, "platform", "win32"), \
             mock.patch.object(speech.subprocess, "run") as run:
            speech.speak(evil, voice="Microsoft Zira Desktop")
        args, kwargs = run.call_args
        self.assertNotIn(evil, " ".join(args[0]))
        self.assertEqual(kwargs["env"]["SESAME_SAY"], evil)


if __name__ == "__main__":
    unittest.main()
