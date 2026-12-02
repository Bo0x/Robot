""""Copy me": the webcam watches a child's arms and Sesame copies them with its
front legs. Runs on this PC (MediaPipe pose tracking); the video never leaves it.

Needs the extra packages in requirements-camera.txt (mediapipe, opencv-python).

How arms become legs (as in a mirror, by default):
- Raise one arm: Sesame shifts its weight onto three legs (like its wave)
  and lifts the matching front leg as high as your arm.
- Raise both arms: Sesame sits up and lifts both front legs.
- Arms down: Sesame stands.
"""

from __future__ import annotations

import math
import os
import sys
import time
import urllib.request
from pathlib import Path

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
             "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task")
MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "pose_landmarker_lite.task"

# MediaPipe pose landmark numbers (the person's own left/right).
L_SHOULDER, R_SHOULDER, L_WRIST, R_WRIST, L_HIP, R_HIP = 11, 12, 15, 16, 23, 24
MIN_VISIBILITY = 0.5

STAND = {"R1": 135, "R2": 45, "L1": 45, "L2": 135, "R4": 0, "R3": 180, "L3": 0, "L4": 180}
# Weight shift onto three legs before lifting the front-left foot (from the wave trick),
# and its mirror image for the front-right foot.
LIFT_LEFT_STANCE = {"R1": 100, "L2": 90, "R4": 80}
LIFT_RIGHT_STANCE = {"L1": 80, "R2": 90, "L4": 100}
# Sitting up on the back legs (from the "cute" trick), for both arms up.
SIT_STANCE = {"R1": 180, "R2": 20, "L1": 0, "L2": 160, "R4": 180, "L4": 0}

FACES = {"stand": "happy", "left": "excited", "right": "excited", "both": "love"}
SEND_INTERVAL = 0.1        # at most 10 updates a second
JOINT_SPEED = 250          # degrees per second on the robot
MIN_CHANGE = 3             # degrees; smaller changes are not sent


class CopyMeError(Exception):
    """Copy-me mode can't run; the message says why."""


def arm_elevation(shoulder, wrist, hip, aspect: float = 1.0) -> float:
    """Angle of the arm from hanging down (0) through sideways (90) to straight
    up (180), from image coordinates (x, y in 0..1, y downwards)."""
    down = ((hip[0] - shoulder[0]) * aspect, hip[1] - shoulder[1])
    arm = ((wrist[0] - shoulder[0]) * aspect, wrist[1] - shoulder[1])
    n1 = math.hypot(*down)
    n2 = math.hypot(*arm)
    if n1 < 1e-6 or n2 < 1e-6:
        return 0.0
    cos = (down[0] * arm[0] + down[1] * arm[1]) / (n1 * n2)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


class CopyMapper:
    """Turns arm angles into robot joint angles, smoothly and safely.

    Feed it the person's left/right arm elevation (degrees, or None when the
    arm isn't visible) for every camera frame. A leg only lifts after the
    body has shifted its weight, and small arm movements near the
    thresholds don't make the robot wobble (hysteresis).
    """

    LIFT_ABOVE = 55.0
    LOWER_BELOW = 35.0
    SETTLE_S = 0.35
    LOST_S = 1.0

    def __init__(self, mirror: bool = True, smoothing: float = 0.5):
        self.mirror = mirror
        self.alpha = smoothing
        self.elev = {"L3": None, "R3": None}  # smoothed, per robot foot
        self.lifted = {"L3": False, "R3": False}
        self.following = {"L3": False, "R3": False}
        self.state = "stand"
        self.state_since = 0.0
        self.last_seen = None

    def _feet_from_person(self, person_left, person_right):
        # Facing the robot like a mirror, your right arm is on the robot's left side.
        if self.mirror:
            return {"L3": person_right, "R3": person_left}
        return {"L3": person_left, "R3": person_right}

    def update(self, person_left, person_right, now: float) -> tuple[dict, str]:
        """Returns (joint angles for all 8 joints, state name)."""
        feet = self._feet_from_person(person_left, person_right)
        if person_left is not None or person_right is not None:
            self.last_seen = now
        lost = self.last_seen is None or now - self.last_seen > self.LOST_S

        for foot, raw in feet.items():
            if lost or raw is None:
                if lost:
                    self.elev[foot] = None
                    self.lifted[foot] = False
                continue
            prev = self.elev[foot]
            value = raw if prev is None else prev + self.alpha * (raw - prev)
            self.elev[foot] = value
            if self.lifted[foot]:
                self.lifted[foot] = value > self.LOWER_BELOW
            else:
                self.lifted[foot] = value > self.LIFT_ABOVE

        left, right = self.lifted["L3"], self.lifted["R3"]
        state = "both" if left and right else "left" if left else "right" if right else "stand"
        if state != self.state:
            self.state = state
            self.state_since = now
        settled = now - self.state_since >= self.SETTLE_S

        angles = dict(STAND)
        if state == "left":
            angles.update(LIFT_LEFT_STANCE)
        elif state == "right":
            angles.update(LIFT_RIGHT_STANCE)
        elif state == "both":
            angles.update(SIT_STANCE)

        for foot in ("L3", "R3"):
            if not self.lifted[foot]:
                self.following[foot] = False
                continue
            # Lift only once the weight has shifted (or if already lifted).
            if settled or self.following[foot]:
                self.following[foot] = True
                e = max(0.0, min(180.0, self.elev[foot]))
                angles[foot] = round(e) if foot == "L3" else round(180 - e)
        return angles, state


def ensure_model(log=print) -> Path:
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 100_000:
        return MODEL_PATH
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    log("   Downloading the pose tracking model (6 MB, once)...")
    tmp = MODEL_PATH.with_suffix(".part")
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=60) as resp, open(tmp, "wb") as f:
            f.write(resp.read())
        os.replace(tmp, MODEL_PATH)
    except OSError as e:
        raise CopyMeError(f"could not download the pose model ({e}). Download it from\n  {MODEL_URL}\n"
                          f"and save it as {MODEL_PATH}") from e
    return MODEL_PATH


def _landmark_xy(lms, i):
    p = lms[i]
    vis = getattr(p, "visibility", 1.0)
    if vis is not None and vis < MIN_VISIBILITY:
        return None
    return (p.x, p.y)


def elevations_from_landmarks(lms, aspect: float):
    """(person_left, person_right) arm elevations, None when not visible."""
    out = []
    for sh, wr, hip, other_hip in ((L_SHOULDER, L_WRIST, L_HIP, R_HIP), (R_SHOULDER, R_WRIST, R_HIP, L_HIP)):
        s, w = _landmark_xy(lms, sh), _landmark_xy(lms, wr)
        h = _landmark_xy(lms, hip) or _landmark_xy(lms, other_hip)
        if s is None or w is None:
            out.append(None)
            continue
        if h is None:  # hips out of the picture: assume the body is upright
            h = (s[0], s[1] + 0.3)
        out.append(arm_elevation(s, w, h, aspect))
    return out[0], out[1]


def open_camera(cv2, camera, rotate: int = 0):
    """A webcam on this PC (a number) or the robot's own camera (an http:// address,
    its picture turned clockwise by `rotate` degrees)."""
    if isinstance(camera, str) and camera.startswith("http"):
        from .head import CameraStream
        cap = CameraStream(camera, cv2, rotate=rotate)
        if not cap.isOpened():
            raise CopyMeError(f"cannot see through the robot's camera ({cap.error})")
        return cap
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    cap = cv2.VideoCapture(int(camera), backend)
    if not cap.isOpened():
        raise CopyMeError(f"cannot open webcam {camera}. Is it plugged in, and not used by another app?")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    return cap


def run_copy_me(robot, seconds: float = 60.0, camera: int | str = 0, mirror: bool = True,
                show: bool = True, should_stop=None, log=print, rotate: int = 0) -> None:
    """Copy the person in front of the camera until time runs out, Q/Esc is
    pressed in the preview window, or should_stop() returns True.
    camera: a webcam number, or the robot's camera stream address (head.py),
    whose picture is turned clockwise by `rotate` degrees."""
    try:
        import cv2
        import mediapipe as mp
    except ImportError as e:
        raise CopyMeError("copy-me needs extra packages: pip install -r requirements-camera.txt") from e
    from .robot import RobotError

    model = ensure_model(log)
    cap = open_camera(cv2, camera, rotate)

    vision = mp.tasks.vision
    options = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
    )
    mapper = CopyMapper(mirror=mirror)
    window = "Sesame - copy me (Q to stop)"
    last_sent: dict | None = None
    last_state = None
    last_send_t = 0.0
    start = time.monotonic()
    warned = False
    try:
        robot.joints(STAND, speed=JOINT_SPEED, face="happy")
        last_sent, last_state = dict(STAND), "stand"
    except RobotError as e:
        cap.release()
        if e.code == 404:
            raise CopyMeError("the robot's firmware is too old for copy-me: flash firmware 2.0") from e
        raise CopyMeError(str(e)) from e

    log("   Copy me! Stand back so the camera sees your arms. Raise them, and Sesame copies you.")
    try:
        with vision.PoseLandmarker.create_from_options(options) as landmarker:
            while True:
                now = time.monotonic()
                if now - start > seconds or (should_stop and should_stop()):
                    break
                ok, frame = cap.read()
                if not ok:
                    if getattr(cap, "error", None) is not None:
                        raise CopyMeError(f"lost the robot's camera ({cap.error})")
                    time.sleep(0.05)
                    continue
                h, w = frame.shape[:2]
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                result = landmarker.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int((now - start) * 1000))
                left = right = None
                lms = result.pose_landmarks[0] if result.pose_landmarks else None
                if lms:
                    left, right = elevations_from_landmarks(lms, w / h)
                angles, state = mapper.update(left, right, now)

                changed = (last_sent is None or state != last_state or
                           any(abs(angles[k] - last_sent[k]) >= MIN_CHANGE for k in angles))
                if changed and now - last_send_t >= SEND_INTERVAL:
                    try:
                        robot.joints(angles, speed=JOINT_SPEED,
                                     face=FACES[state] if state != last_state else None)
                        last_sent, last_state, last_send_t = angles, state, now
                    except RobotError as e:
                        if not warned:
                            log(f"   ! {e}")
                            warned = True

                if show:
                    view = cv2.flip(frame, 1) if mirror else frame
                    _draw_preview(cv2, view, lms, state, seconds - (now - start), mirror)
                    cv2.imshow(window, view)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), ord("Q"), 27):
                        break
                    if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                        break  # window closed
    finally:
        cap.release()
        if show:
            cv2.destroyAllWindows()
            cv2.waitKey(1)
        try:
            robot.command("stand")
        except RobotError:
            pass


def _draw_preview(cv2, image, lms, state, remaining, mirror):
    h, w = image.shape[:2]
    if lms:
        def pt(i):
            x = 1.0 - lms[i].x if mirror else lms[i].x
            return int(x * w), int(lms[i].y * h)
        for a, b in ((L_SHOULDER, 13), (13, L_WRIST), (R_SHOULDER, 14), (14, R_WRIST),
                     (L_SHOULDER, R_SHOULDER), (L_SHOULDER, L_HIP), (R_SHOULDER, R_HIP), (L_HIP, R_HIP)):
            cv2.line(image, pt(a), pt(b), (0, 200, 255), 3)
    cv2.rectangle(image, (0, h - 30), (w, h), (0, 0, 0), -1)
    label = {"stand": "arms down", "left": "one arm up", "right": "one arm up", "both": "both arms up"}[state]
    text = f"{label}   {max(0, int(remaining))}s left   Q = stop"
    cv2.putText(image, text, (10, h - 9), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
