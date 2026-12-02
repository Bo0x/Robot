"""The robot's eyes and ears: a XIAO ESP32S3 Sense on the robot (firmware/sesame-head).

With it, the PC can be in another room: Sesame listens through the robot's
own microphone and sees through its camera, over the home Wi-Fi. Nothing
leaves the home network; speech recognition and pose tracking run on the PC.

- NetworkMicrophone: the same interface as voice.Microphone, fed by the head.
  It reconnects by itself when the robot is switched off and on again.
- CameraStream: enough of cv2.VideoCapture for copy-me, fed by the head's
  MJPEG stream (always the newest picture, so the robot never lags behind).
"""

from __future__ import annotations

import json
import queue
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_ADDRESS = "sesame-head.local"
HTTP_PORT = 80
CAMERA_PORT = 81
MIC_PORT = 82
MIC_RATE = 16000
FRAME_SAMPLES = MIC_RATE * 30 // 1000  # voice.FRAME_SAMPLES (30 ms)
RESUME_DISCARD_S = 0.4  # after the robot talks: drop the end of its own voice still on the way


class HeadError(Exception):
    pass


class Head:
    """The head at `address` (e.g. "sesame-head.local" or "192.168.1.43")."""

    def __init__(self, address: str = DEFAULT_ADDRESS, key: str = "", timeout: float = 3.0,
                 http_port: int = HTTP_PORT, mic_port: int = MIC_PORT, camera_port: int = CAMERA_PORT):
        address = address.split("://", 1)[-1].strip("/")
        self.host = address.split(":")[0]
        self.key = key
        self.timeout = timeout
        self.http_port = http_port
        self.mic_port = mic_port
        self.camera_port = camera_port
        self.rotate = 0  # CAMERA_ROTATE on the head (read by status())

    def _query(self) -> str:
        return "?" + urllib.parse.urlencode({"key": self.key}) if self.key else ""

    def status(self) -> dict:
        url = f"http://{self.host}:{self.http_port}/status"
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise HeadError(f"cannot reach the robot's eyes and ears at {self.host} ({e})") from e
        if not isinstance(data, dict) or not data.get("head"):
            raise HeadError(f"{self.host} is not a Sesame head")
        rotate = data.get("rotate", 0)
        self.rotate = rotate if rotate in (0, 90, 180, 270) else 0
        return data

    def stream_url(self) -> str:
        return f"http://{self.host}:{self.camera_port}/stream{self._query()}"

    def mic_path(self) -> str:
        return f"/mic{self._query()}"

    def __str__(self) -> str:
        return self.host


def find_head(address: str, key: str = "", wait_s: float = 0.0, log=print) -> Head | None:
    """The head if it answers (retrying for up to wait_s seconds), else None."""
    head = Head(address, key)
    deadline = time.monotonic() + wait_s
    while True:
        try:
            head.status()
            return head
        except HeadError:
            if time.monotonic() >= deadline:
                return None
        time.sleep(2.0)


def open_stream(host: str, port: int, path: str, timeout: float) -> tuple[socket.socket, bytes]:
    """GET path; returns the socket and any body bytes already received.
    Raises HeadError for a refusal (wrong key...), OSError if unreachable."""
    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        sock.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = sock.recv(4096)
            if not chunk:
                raise OSError("connection closed")
            data += chunk
            if len(data) > 16384:
                raise OSError("bad reply")
        head, body = data.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0].decode("latin-1")
        if " 200 " not in status + " ":
            reason = body.decode("utf-8", "replace").strip()
            raise HeadError(f"the robot's eyes and ears said {status.split(' ', 1)[-1]}"
                            + (f": {reason}" if reason else ""))
        return sock, body
    except BaseException:
        sock.close()
        raise


# ---------------------------------------------------------------------------
# Microphone
# ---------------------------------------------------------------------------

class NetworkMicrophone:
    """The robot's microphone, with the interface of voice.Microphone."""

    def __init__(self, head: Head, log=print, retry_s: float = 3.0):
        try:
            import numpy as np
        except ImportError as e:
            from .voice import VoiceError
            raise VoiceError("voice input needs extra packages: pip install -r requirements-voice.txt") from e
        self.np = np
        self.head = head
        self.log = log
        self.retry_s = retry_s
        self.frames: queue.Queue = queue.Queue(maxsize=2000)
        self._paused = threading.Event()
        self._quit = threading.Event()
        self._discard_until = 0.0
        self._sock = None
        self._thread = None
        self.connected = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="robot-mic")
        self._thread.start()

    def stop(self) -> None:
        self._quit.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2)

    def pause(self) -> None:
        self._paused.set()

    def resume(self) -> None:
        self.flush()
        self._discard_until = time.monotonic() + RESUME_DISCARD_S
        self._paused.clear()

    def flush(self) -> None:
        try:
            while True:
                self.frames.get_nowait()
        except queue.Empty:
            pass

    def read(self, timeout: float = 0.5):
        try:
            return self.frames.get(timeout=timeout)
        except queue.Empty:
            return None

    def _run(self) -> None:
        warned = False
        while not self._quit.is_set():
            try:
                sock, pending = open_stream(self.head.host, self.head.mic_port, self.head.mic_path(),
                                            timeout=5.0)
            except HeadError as e:
                if not warned:
                    self.log(f"   ! {e}")
                    warned = True
                self._quit.wait(self.retry_s * 3)
                continue
            except OSError:
                if not warned:
                    self.log("   (the robot's microphone isn't reachable; waiting for the robot...)")
                    warned = True
                self._quit.wait(self.retry_s)
                continue
            if warned:
                self.log("   (connected to the robot's microphone)")
            warned = False
            self._sock = sock
            self.connected.set()
            try:
                sock.settimeout(5.0)  # the head sends all the time: silence for 5 s = it's gone
                self._pump(sock, pending)
            except OSError:
                pass
            finally:
                self.connected.clear()
                self._sock = None
                sock.close()
            if not self._quit.is_set():
                self.log("   (lost the robot's microphone; reconnecting when the robot is back...)")
                warned = True
                self._quit.wait(1.0)

    def _pump(self, sock, pending: bytes) -> None:
        frame_bytes = FRAME_SAMPLES * 2
        buf = bytearray(pending)
        while not self._quit.is_set():
            while len(buf) >= frame_bytes:
                chunk = bytes(buf[:frame_bytes])
                del buf[:frame_bytes]
                self._deliver(chunk)
            data = sock.recv(8192)
            if not data:
                return
            buf += data

    def _deliver(self, chunk: bytes) -> None:
        if self._paused.is_set() or time.monotonic() < self._discard_until:
            return
        frame = self.np.frombuffer(chunk, dtype="<i2").astype(self.np.float32) / 32768.0
        try:
            self.frames.put_nowait(frame)
        except queue.Full:
            pass


# ---------------------------------------------------------------------------
# Camera
# ---------------------------------------------------------------------------

class CameraStream:
    """The robot's camera for copy-me: read() returns (ok, BGR image) like
    cv2.VideoCapture, always the most recent picture, turned clockwise by
    `rotate` degrees (how the board sits in its pod: CAMERA_ROTATE)."""

    def __init__(self, url: str, cv2=None, timeout: float = 5.0, rotate: int = 0):
        parts = urllib.parse.urlsplit(url)
        self.host = parts.hostname or ""
        self.port = parts.port or 80
        self.path = parts.path + (f"?{parts.query}" if parts.query else "")
        self.cv2 = cv2
        self.timeout = timeout
        self.rotate = rotate
        self._latest: bytes | None = None
        self._seq = 0
        self._read_seq = 0
        self._cond = threading.Condition()
        self._quit = threading.Event()
        self._sock = None
        self.error: Exception | None = None
        try:
            self._sock, pending = open_stream(self.host, self.port, self.path, timeout)
        except (HeadError, OSError) as e:
            self.error = e
            return
        self._thread = threading.Thread(target=self._run, args=(pending,), daemon=True, name="robot-camera")
        self._thread.start()

    def isOpened(self) -> bool:
        return self._sock is not None and self.error is None

    def set(self, *_args) -> bool:
        return False  # the picture size is set on the robot

    def read_jpeg(self, timeout: float = 2.0) -> bytes | None:
        """The next picture (as JPEG bytes) newer than the last one read."""
        with self._cond:
            if self._seq == self._read_seq:
                self._cond.wait(timeout)
            if self._seq == self._read_seq:
                return None
            self._read_seq = self._seq
            return self._latest

    def read(self):
        jpeg = self.read_jpeg()
        if jpeg is None:
            return False, None
        np = __import__("numpy")
        image = self.cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), self.cv2.IMREAD_COLOR)
        if image is None:
            return False, None
        turn = {90: "ROTATE_90_CLOCKWISE", 180: "ROTATE_180", 270: "ROTATE_90_COUNTERCLOCKWISE"}
        if self.rotate in turn:
            image = self.cv2.rotate(image, getattr(self.cv2, turn[self.rotate]))
        return True, image

    def release(self) -> None:
        self._quit.set()
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._sock.close()

    def _run(self, pending: bytes) -> None:
        buf = bytearray(pending)
        try:
            self._sock.settimeout(self.timeout)
            while not self._quit.is_set():
                # Each part: "--frame\r\nContent-Type: image/jpeg\r\nContent-Length: N\r\n\r\n<N bytes>\r\n"
                while b"\r\n\r\n" not in buf:
                    if not self._fill(buf):
                        return
                header, _, rest = bytes(buf).partition(b"\r\n\r\n")
                length = None
                for line in header.split(b"\r\n"):
                    name, _, value = line.partition(b":")
                    if name.strip().lower() == b"content-length":
                        length = int(value.strip())
                if length is None or length > 2_000_000:
                    self.error = HeadError("bad camera stream")
                    return
                buf = bytearray(rest)
                while len(buf) < length:
                    if not self._fill(buf):
                        return
                jpeg = bytes(buf[:length])
                del buf[:length]
                with self._cond:
                    self._latest = jpeg
                    self._seq += 1
                    self._cond.notify_all()
        except (OSError, ValueError) as e:
            if not self._quit.is_set():
                self.error = e
        finally:
            with self._cond:
                self._cond.notify_all()

    def _fill(self, buf: bytearray) -> bool:
        data = self._sock.recv(65536)
        if not data:
            return False
        buf += data
        return True
