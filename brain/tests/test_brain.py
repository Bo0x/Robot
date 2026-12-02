"""Tests for Sesame Brain. Run from the brain/ folder:  python -m unittest -v"""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from sesame_brain import llm, robot, speech
from sesame_brain.llm import Brain, LLMError, parse_plan
from sesame_brain.robot import DryRunRobot, Robot, RobotError, perform


def firmware_parse(body: str):
    """Python port of handleApiCommand()'s hand-written parser in
    firmware/sesame-firmware-main.ino, to prove our requests are understood."""
    face_start = body.find('"face":"')
    if face_start == -1:
        face_start = body.find('"face": "')
    face_only = face_start > 0 and body.find('"command":') == -1 and body.find('"command": ') == -1
    command = face = ""
    if face_start > 0:
        face_start = body.find('"', face_start + 6) + 1
        face_end = body.find('"', face_start)
        if face_end > face_start:
            face = body[face_start:face_end]
    if not face_only:
        cmd_start = body.find('"command":"')
        if cmd_start == -1:
            cmd_start = body.find('"command": "')
        if cmd_start == -1:
            return None
        cmd_start = body.find('"', cmd_start + 10) + 1
        cmd_end = body.find('"', cmd_start)
        if cmd_end <= cmd_start:
            return None
        command = body[cmd_start:cmd_end]
    return {"command": command, "face": face, "face_only": face_only}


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
            # A trick "finishes" after two status polls, like the firmware clearing it.
            if st["current"] in robot.POSE_COMMANDS and st["status_calls"] >= 2:
                st["current"] = ""
            self._send(200, {"currentCommand": st["current"], "currentFace": st["face"]})
        else:
            self._send(404, {"error": "Not found"})

    def do_POST(self):
        st = self.server.state
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        st["bodies"].append(body)
        parsed = firmware_parse(body)
        if parsed is None:
            self._send(400, {"error": "Missing command field"})
            return
        if parsed["face"]:
            st["face"] = parsed["face"]
        if not parsed["face_only"]:
            st["current"] = "" if parsed["command"] == "stop" else parsed["command"]
            st["status_calls"] = 0
            st["commands"].append(parsed["command"])
        self._send(200, {"status": "ok"})


class FakeServer:
    def __init__(self, handler):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class FirmwareParserTest(unittest.TestCase):
    def test_compact_body_is_understood(self):
        self.assertEqual(firmware_parse('{"command":"dance"}'),
                         {"command": "dance", "face": "", "face_only": False})
        self.assertEqual(firmware_parse('{"face":"talk_happy"}'),
                         {"command": "", "face": "talk_happy", "face_only": True})


class RobotClientTest(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer(FakeRobotHandler)
        self.server.httpd.state = {"current": "", "face": "default", "bodies": [],
                                   "commands": [], "status_calls": 0}
        self.state = self.server.httpd.state
        self.robot = Robot(self.server.url)

    def tearDown(self):
        self.server.close()

    def test_url_without_scheme(self):
        self.assertEqual(Robot("192.168.4.1/").base_url, "http://192.168.4.1")

    def test_command_and_face_bodies(self):
        self.robot.command("wave")
        self.robot.face("love")
        self.assertEqual(self.state["bodies"], ['{"command":"wave"}', '{"face":"love"}'])
        self.assertEqual(self.state["face"], "love")

    def test_walk_is_followed_by_stop(self):
        sleeps = []
        perform(self.robot, "forward", 99, sleep=sleeps.append)
        self.assertEqual(self.state["commands"], ["forward", "stop"])
        self.assertEqual(sleeps, [robot.MAX_WALK_SECONDS])

    def test_trick_waits_until_finished(self):
        perform(self.robot, "dance")
        self.assertEqual(self.state["commands"], ["dance"])
        self.assertEqual(self.state["current"], "")

    def test_unknown_command_rejected_locally(self):
        with self.assertRaises(ValueError):
            perform(self.robot, "jump")
        self.assertEqual(self.state["commands"], [])

    def test_unreachable_robot(self):
        with self.assertRaises(RobotError):
            Robot("http://127.0.0.1:9", timeout=0.5).status()


class ParsePlanTest(unittest.TestCase):
    def test_valid_plan(self):
        plan = parse_plan(json.dumps({
            "say": "Watch   my moves!", "emotion": "excited",
            "actions": [{"command": "dance"}, {"command": "forward", "seconds": 2}],
        }))
        self.assertEqual(plan.say, "Watch my moves!")
        self.assertEqual(plan.emotion, "excited")
        self.assertEqual([(a.command, a.seconds) for a in plan.actions],
                         [("dance", None), ("forward", 2.0)])

    def test_unsafe_values_are_cleaned(self):
        plan = parse_plan(json.dumps({
            "say": "x" * 1000, "emotion": "furious",
            "actions": [{"command": "jump"}, {"command": "left", "seconds": 500},
                        {"command": "right", "seconds": "abc"}, "dance"]
                       + [{"command": "wave"}] * 10,
        }))
        self.assertEqual(len(plan.say), llm.MAX_SAY_CHARS)
        self.assertEqual(plan.emotion, "happy")
        self.assertEqual(len(plan.actions), llm.MAX_ACTIONS)
        self.assertEqual(plan.actions[0].command, "left")
        self.assertEqual(plan.actions[0].seconds, robot.MAX_WALK_SECONDS)
        self.assertEqual(plan.actions[1].seconds, 2.0)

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
        content = json.dumps({"say": "Hi!", "emotion": "happy", "actions": [{"command": "wave"}]})
        data = json.dumps({"message": {"role": "assistant", "content": content}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class BrainTest(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer(FakeOllamaHandler)
        self.server.httpd.requests = []

    def tearDown(self):
        self.server.close()

    def test_ask_sends_schema_and_keeps_short_history(self):
        brain = Brain(ollama_url=self.server.url)
        for i in range(10):
            plan = brain.ask(f"hello {i}")
        self.assertEqual(plan.actions[0].command, "wave")
        req = self.server.httpd.requests[-1]
        self.assertEqual(req["format"], llm.RESPONSE_SCHEMA)
        self.assertFalse(req["stream"])
        self.assertEqual(req["messages"][0]["role"], "system")
        self.assertEqual(req["messages"][-1]["content"], "hello 9")
        self.assertEqual(len(brain.history), 2 * llm.HISTORY_TURNS)

    def test_missing_model_message(self):
        with self.assertRaises(LLMError) as ctx:
            Brain(model="missing", ollama_url=self.server.url).ask("hi")
        self.assertIn("ollama pull missing", str(ctx.exception))

    def test_ollama_not_running(self):
        with self.assertRaises(LLMError):
            Brain(ollama_url="http://127.0.0.1:9", timeout=0.5).ask("hi")


class SpeechTest(unittest.TestCase):
    def test_text_is_passed_by_environment_not_script(self):
        evil = "hi'); Remove-Item C:\\ -Recurse; ('"
        with mock.patch.object(speech.sys, "platform", "win32"), \
             mock.patch.object(speech.subprocess, "run") as run:
            speech.speak(evil, voice="Microsoft Zira Desktop")
        args, kwargs = run.call_args
        self.assertNotIn(evil, " ".join(args[0]))
        self.assertEqual(kwargs["env"]["SESAME_SAY"], evil)


class DryRunTest(unittest.TestCase):
    def test_dry_run_logs_actions(self):
        bot = DryRunRobot(speedup=1000)
        with mock.patch("builtins.print"):
            perform(bot, "left", 1)
            perform(bot, "bow")
        self.assertEqual(bot.log, [("command", "left"), ("command", "stop"), ("command", "bow")])


if __name__ == "__main__":
    unittest.main()
