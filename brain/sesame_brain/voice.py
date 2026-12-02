"""Voice input: the microphone, speech detection and Whisper speech-to-text.

Everything runs on this PC; no audio leaves it. Needs the extra packages in
requirements-voice.txt (faster-whisper, sounddevice, numpy).

- Push-to-talk: press Enter, speak, stop talking. Recording ends by itself.
- Hands-free: always listening; say "Sesame, ..." to talk to the robot.
"""

from __future__ import annotations

import os
import queue
import re
import sys
import threading
import time
from collections import deque

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000

DEFAULT_MODEL = "small.en"
WAKE_WORD = "sesame"
# What Whisper may hear instead of "Sesame".
WAKE_VARIANTS = ("sesame", "sesami", "sesamy", "sezame", "sessame", "sesamie", "sasame",
                 "sesame's", "says me", "sesam")
GREETINGS = {"hey", "hi", "hello", "ok", "okay", "oh", "yo", "dear", "so", "and"}
STOP_WORDS = {"stop", "stop it", "stop stop", "freeze", "halt", "stop moving", "stop please"}
# Phrases Whisper tends to invent from silence or noise.
HALLUCINATIONS = {"", "you", "thank you", "thanks", "thank you very much", "thanks for watching",
                  "thank you for watching", "bye", "okay", "ok", "so", "uh", "um", "hmm"}
INITIAL_PROMPT = "Sesame the robot. Dance, wave, push-ups, bow, crab, worm, copy me."


class VoiceError(Exception):
    """Voice input can't start; the message says how to fix it."""


def _need_numpy():
    try:
        import numpy as np
    except ImportError as e:
        raise VoiceError("voice input needs extra packages: pip install -r requirements-voice.txt") from e
    return np


# ---------------------------------------------------------------------------
# Speech detection (when does someone start and stop talking?)
# ---------------------------------------------------------------------------

class SpeechDetector:
    """Cuts a stream of 30 ms audio frames into utterances, using loudness.

    The background noise level is learned continuously, so it works in a quiet
    bedroom and in a noisy living room. Whisper's own voice filter then
    removes anything that wasn't speech.
    """

    def __init__(self, start_frames: int = 3, end_silence_s: float = 0.8,
                 max_utterance_s: float = 15.0, min_speech_s: float = 0.3,
                 preroll_frames: int = 10, min_level: float = 0.006, ratio: float = 3.0,
                 noise_window_s: float = 5.0):
        self.np = _need_numpy()
        self.start_frames = start_frames
        self.end_frames = int(end_silence_s * 1000 / FRAME_MS)
        self.max_frames = int(max_utterance_s * 1000 / FRAME_MS)
        self.min_voiced = int(min_speech_s * 1000 / FRAME_MS)
        self.min_level = min_level
        self.ratio = ratio
        self.noise = min_level / 2
        # Background level = a low percentile of the last few seconds, so a fan
        # or a TV that switches on raises the bar instead of counting as speech.
        self._levels: deque = deque(maxlen=int(noise_window_s * 1000 / FRAME_MS))
        self._preroll: deque = deque(maxlen=preroll_frames)
        self.reset()

    def reset(self) -> None:
        """Forget the current utterance (the learned background level stays)."""
        self._frames: list = []
        self._loud_run = 0
        self._quiet_run = 0
        self._voiced = 0
        self.in_speech = False
        self._preroll.clear()

    @property
    def threshold(self) -> float:
        return max(self.min_level, self.noise * self.ratio)

    def feed(self, frame):
        """Add one frame (float32 mono, -1..1). Returns a finished utterance or None."""
        np = self.np
        level = float(np.sqrt(np.mean(np.square(frame, dtype=np.float64)))) if len(frame) else 0.0
        self._levels.append(level)
        if len(self._levels) >= 10:
            self.noise = float(np.percentile(self._levels, 10))
        loud = level > self.threshold
        if not self.in_speech:
            if not loud:
                self._loud_run = 0
                self._preroll.append(frame)
                return None
            self._loud_run += 1
            self._preroll.append(frame)
            if self._loud_run < self.start_frames:
                return None
            self.in_speech = True
            self._frames = list(self._preroll)
            self._voiced = self._loud_run
            self._quiet_run = 0
            return None

        self._frames.append(frame)
        if loud:
            self._voiced += 1
            self._quiet_run = 0
        else:
            self._quiet_run += 1
        if self._quiet_run >= self.end_frames or len(self._frames) >= self.max_frames:
            frames, voiced = self._frames, self._voiced
            self.reset()
            if voiced < self.min_voiced:
                return None
            return np.concatenate(frames).astype(np.float32)
        return None


# ---------------------------------------------------------------------------
# Microphone
# ---------------------------------------------------------------------------

class Microphone:
    """Records 16 kHz mono in the background. pause() while the PC is talking,
    so Sesame doesn't hear itself."""

    def __init__(self, device=None):
        self.np = _need_numpy()
        try:
            import sounddevice as sd
        except (ImportError, OSError) as e:
            raise VoiceError("microphone support missing: pip install -r requirements-voice.txt") from e
        self._sd = sd
        self.device = device
        self.frames: queue.Queue = queue.Queue(maxsize=2000)
        self._paused = threading.Event()
        self._stream = None

    def _callback(self, indata, _frames, _time, _status):
        if self._paused.is_set():
            return
        try:
            self.frames.put_nowait(indata[:, 0].copy())
        except queue.Full:
            pass

    def start(self) -> None:
        try:
            self._stream = self._sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                blocksize=FRAME_SAMPLES, device=self.device, callback=self._callback)
            self._stream.start()
        except Exception as e:  # PortAudioError, ValueError for a bad device
            raise VoiceError(f"cannot open the microphone ({e}). Check it is plugged in and "
                             "allowed in Windows Settings > Privacy > Microphone.") from e

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def pause(self) -> None:
        self._paused.set()

    def resume(self) -> None:
        self.flush()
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


def list_microphones() -> list[str]:
    try:
        import sounddevice as sd
    except (ImportError, OSError):
        return []
    out = []
    for i, dev in enumerate(sd.query_devices()):
        if dev.get("max_input_channels", 0) > 0:
            out.append(f"{i}: {dev['name']}")
    return out


# ---------------------------------------------------------------------------
# Whisper
# ---------------------------------------------------------------------------

def _add_nvidia_dll_dirs() -> None:
    """On Windows, pip's nvidia-cublas-cu12 / nvidia-cudnn-cu12 put their DLLs
    in site-packages/nvidia/*/bin, which Windows doesn't search by itself."""
    if sys.platform != "win32":
        return
    try:
        import nvidia  # namespace package from the nvidia-* wheels
    except ImportError:
        return
    for base in list(getattr(nvidia, "__path__", [])):
        for sub in os.listdir(base):
            d = os.path.join(base, sub, "bin")
            if os.path.isdir(d):
                try:
                    os.add_dll_directory(d)
                except OSError:
                    pass
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


def _cuda_ready() -> tuple[bool, str]:
    """CTranslate2 crashes (not just errors) if cuBLAS/cuDNN are missing at the
    first transcription, so check that they load before choosing the GPU."""
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() < 1:
            return False, "no NVIDIA GPU found"
    except Exception as e:
        return False, f"ctranslate2: {e}"
    import ctypes
    names = (("cublas64_12.dll", "cudnn_ops64_9.dll") if sys.platform == "win32"
             else ("libcublas.so.12", "libcudnn_ops.so.9"))
    for name in names:
        try:
            ctypes.CDLL(name)
        except OSError:
            return False, f"{name} not found (pip install -r requirements-gpu.txt)"
    return True, ""


def clean_transcript(text: str) -> str:
    return " ".join(text.replace("\n", " ").split()).strip()


def _normalized(text: str) -> str:
    return re.sub(r"[^a-z' ]", "", text.lower()).strip()


def is_hallucination(text: str) -> bool:
    return _normalized(text) in HALLUCINATIONS


def split_wake_word(text: str, wake: str = WAKE_WORD) -> tuple[bool, str]:
    """'Hey Sesame, do a dance!' -> (True, 'do a dance!'). The wake word must be
    the first word, or come after a greeting ("hey", "okay", ...)."""
    variants = (wake.lower(),) if wake.lower() != WAKE_WORD else WAKE_VARIANTS
    words = text.split()
    for i, word in enumerate(words[:4]):
        if i > 0 and _normalized(words[i - 1]) not in GREETINGS:
            break
        w = _normalized(word)
        pair = _normalized(" ".join(words[i:i + 2]))
        for v in variants:
            if w == v or w == v + "s":
                rest = " ".join(words[i + 1:])
                return True, rest.lstrip(",.!?;: ").strip()
            if " " in v and pair == v:
                rest = " ".join(words[i + 2:])
                return True, rest.lstrip(",.!?;: ").strip()
    return False, text


def is_stop(text: str) -> bool:
    return _normalized(text).rstrip(" !.") in STOP_WORDS


class Transcriber:
    """faster-whisper on the GPU (CUDA) when possible, else on the CPU."""

    def __init__(self, model: str = DEFAULT_MODEL, device: str = "auto", log=print):
        _add_nvidia_dll_dirs()
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise VoiceError("speech recognition missing: pip install -r requirements-voice.txt") from e
        np = _need_numpy()
        self.np = np
        self.model_name = model
        self.model = None
        if device in ("auto", "cuda"):
            ok, why = _cuda_ready()
            if ok:
                try:
                    self.model = WhisperModel(model, device="cuda", compute_type="float16")
                    self._run(np.zeros(SAMPLE_RATE, dtype=np.float32))  # fails early if CUDA is broken
                    self.device = "cuda"
                except Exception as e:
                    why = str(e)
                    self.model = None
            if self.model is None:
                if device == "cuda":
                    raise VoiceError(f"can't use the GPU for Whisper: {why}")
                log(f"   (speech recognition on the CPU: {why})")
        if self.model is None:
            self.model = WhisperModel(model, device="cpu", compute_type="int8")
            self.device = "cpu"

    def _run(self, audio):
        segments, _info = self.model.transcribe(
            audio, language="en", beam_size=5 if getattr(self, "device", "cpu") == "cuda" else 2,
            vad_filter=True, condition_on_previous_text=False,
            initial_prompt=INITIAL_PROMPT, without_timestamps=True,
        )
        return list(segments)

    def transcribe(self, audio) -> str:
        parts = []
        for seg in self._run(audio):
            if seg.no_speech_prob > 0.6 and seg.avg_logprob < -0.8:
                continue
            parts.append(seg.text)
        text = clean_transcript(" ".join(parts))
        return "" if is_hallucination(text) else text


# ---------------------------------------------------------------------------
# Putting it together
# ---------------------------------------------------------------------------

def record_utterance(mic: Microphone, detector: SpeechDetector, wait_s: float = 6.0):
    """Push-to-talk: wait up to wait_s for speech, return it when the speaker pauses."""
    detector.reset()
    mic.flush()
    deadline = time.monotonic() + wait_s
    while True:
        frame = mic.read(timeout=0.5)
        if frame is None:
            if not detector.in_speech and time.monotonic() > deadline:
                return None
            continue
        utterance = detector.feed(frame)
        if utterance is not None:
            return utterance
        if not detector.in_speech and time.monotonic() > deadline:
            return None


class HandsFreeListener(threading.Thread):
    """Listens all the time. Calls on_text(text) for things said to Sesame and
    on_stop() at once when someone says "stop"."""

    def __init__(self, mic: Microphone, transcriber: Transcriber, on_text, on_stop,
                 wake_word: str = WAKE_WORD, awake_seconds: float = 8.0, log=print):
        super().__init__(daemon=True)
        self.mic = mic
        self.transcriber = transcriber
        self.detector = SpeechDetector()
        self.on_text = on_text
        self.on_stop = on_stop
        self.wake_word = wake_word
        self.awake_seconds = awake_seconds
        self.awake_until = 0.0
        self.log = log
        self._quit = threading.Event()

    def stay_awake(self, seconds: float | None = None) -> None:
        """After Sesame answers, the child can reply without the wake word."""
        self.awake_until = time.monotonic() + (seconds or self.awake_seconds)

    def pause(self) -> None:
        self.mic.pause()

    def resume(self) -> None:
        self.detector.reset()
        self.mic.resume()

    def stop(self) -> None:
        self._quit.set()

    def run(self) -> None:
        while not self._quit.is_set():
            frame = self.mic.read(timeout=0.3)
            if frame is None:
                continue
            audio = self.detector.feed(frame)
            if audio is None:
                continue
            try:
                text = self.transcriber.transcribe(audio)
            except Exception as e:  # keep listening whatever happens
                self.log(f"   ! speech recognition failed: {e}")
                continue
            if text:
                self.handle(text)

    def handle(self, text: str) -> None:
        heard_wake, rest = split_wake_word(text, self.wake_word)
        if is_stop(rest if heard_wake else text):  # "stop" always works, wake word or not
            self.on_stop()
            return
        awake = time.monotonic() < self.awake_until
        if heard_wake:
            if rest:
                self.on_text(rest)
            else:
                self.on_text("")  # just "Sesame": the robot says "Yes?"
            self.stay_awake()
        elif awake:
            self.on_text(text)
