"""Speaking, singing and little sound effects.

Sound comes out of the PC's speakers, or, when the robot has a speaker
(firmware/README.md, "Speaker"), it is rendered to a WAV file here and sent to
the robot (RobotSpeaker). On Windows it uses the built-in offline voices, so
nothing needs to be installed.

Singing: the Windows voice can change its pitch word by word, so each word of
a lyric line gets the next note of a short tune. It sounds like a cheerful
robot singing, which is exactly what Sesame is. Jingles and the joke drum
are generated here (no sound files needed).
"""

from __future__ import annotations

import array
import io
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from xml.sax.saxutils import escape

_PS_SCRIPT = (
    "Add-Type -AssemblyName System.Speech;"
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "if ($env:SESAME_VOICE) { $s.SelectVoice($env:SESAME_VOICE) };"
    "$s.Rate = 1;"
    "$s.Speak($env:SESAME_SAY)"
)

# SAPI XML (pitch and speed per word) goes through the older COM interface.
_PS_XML_SCRIPT = (
    "$v = New-Object -ComObject SAPI.SpVoice;"
    "if ($env:SESAME_VOICE) { foreach ($t in $v.GetVoices()) {"
    " if ($t.GetDescription().StartsWith($env:SESAME_VOICE)) { $v.Voice = $t; break } } };"
    "[void]$v.Speak($env:SESAME_SAY, 8)"  # 8 = the text is SAPI XML
)

# The same two, but into a WAV file (22 kHz, 16-bit, mono) for the robot's speaker.
_PS_RENDER = (
    "Add-Type -AssemblyName System.Speech;"
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "if ($env:SESAME_VOICE) { $s.SelectVoice($env:SESAME_VOICE) };"
    "$s.Rate = 1;"
    "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050,"
    " [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono);"
    "$s.SetOutputToWaveFile($env:SESAME_OUT, $f);"
    "$s.Speak($env:SESAME_SAY);"
    "$s.Dispose()"
)
_PS_XML_RENDER = (
    "$v = New-Object -ComObject SAPI.SpVoice;"
    "if ($env:SESAME_VOICE) { foreach ($t in $v.GetVoices()) {"
    " if ($t.GetDescription().StartsWith($env:SESAME_VOICE)) { $v.Voice = $t; break } } };"
    "$fmt = New-Object -ComObject SAPI.SpAudioFormat; $fmt.Type = 22;"  # 22 kHz 16-bit mono
    "$fs = New-Object -ComObject SAPI.SpFileStream; $fs.Format = $fmt;"
    "$fs.Open($env:SESAME_OUT, 3, $false);"
    "$v.AudioOutputStream = $fs;"
    "[void]$v.Speak($env:SESAME_SAY, 8);"
    "$fs.Close()"
)

_PS_LIST_VOICES = (
    "Add-Type -AssemblyName System.Speech;"
    "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() |"
    " ForEach-Object { $_.VoiceInfo.Name + '  (' + $_.VoiceInfo.Culture + ')' }"
)

# Tunes: (speed -10..10, notes as voice pitch -10..10, pause between lines in ms)
TUNES = {
    "happy": (0, [0, 2, 4, 2, 5, 4, 2, 0, 4, 7], 250),
    "lullaby": (-3, [2, 0, -2, 0, 2, 4, 2, 0, -2, -4], 450),
    "march": (1, [0, 0, 4, 4, 7, 7, 4, 4, 0, 2], 200),
    "silly": (2, [-6, 8, -4, 10, -8, 6, 0, 9, -2, 7], 200),
    "robot": (1, [0, 0, 0, 5, 0, 0, 0, 7, 0, 3], 200),
}
LAUGHS = ["Hee hee hee!", "Ha ha ha!", "Ho ho, beep boop!", "Hee hee, that tickles my circuits!"]


def available() -> bool:
    return sys.platform == "win32" or shutil.which("espeak") is not None


def _run_powershell(script: str, text: str, voice: str | None) -> None:
    # The text goes through an environment variable, never into the script
    # itself, so nothing the model says can run as a command.
    env = dict(os.environ, SESAME_SAY=text, SESAME_VOICE=voice or "")
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env=env, check=False, timeout=120,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def speak(text: str, voice: str | None = None) -> None:
    """Say `text` and return when finished. Fails quietly: speech is optional."""
    if not text:
        return
    try:
        if sys.platform == "win32":
            _run_powershell(_PS_SCRIPT, text, voice)
        elif shutil.which("espeak"):
            subprocess.run(["espeak", "--", text], check=False, timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def song_xml(lines: list[str], tune: str = "happy") -> str:
    """SAPI XML that sings `lines`: each word gets the next note of the tune."""
    rate, notes, gap = TUNES.get(tune, TUNES["happy"])
    parts = [f'<rate absspeed="{rate}">']
    for li, line in enumerate(lines):
        words = line.split()
        for wi, word in enumerate(words):
            note = notes[(wi + 2 * li) % len(notes)]
            parts.append(f'<pitch absmiddle="{note}">{escape(word)}</pitch>')
        parts.append(f'<silence msec="{gap}"/>')
    parts.append("</rate>")
    return " ".join(parts)


def sing(lines: list[str], tune: str = "happy", voice: str | None = None) -> None:
    if not lines:
        return
    try:
        if sys.platform == "win32":
            _run_powershell(_PS_XML_SCRIPT, song_xml(lines, tune), voice)
        elif shutil.which("espeak"):
            rate, notes, _gap = TUNES.get(tune, TUNES["happy"])
            for i, line in enumerate(lines):
                pitch = 50 + 4 * notes[(2 * i) % len(notes)]
                subprocess.run(["espeak", "-p", str(pitch), "-s", str(165 + 10 * rate), "--", line],
                               check=False, timeout=60,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def laugh(voice: str | None = None, rng=random) -> None:
    text = rng.choice(LAUGHS)
    try:
        if sys.platform == "win32":
            xml = f'<pitch absmiddle="8"><rate absspeed="3">{escape(text)}</rate></pitch>'
            _run_powershell(_PS_XML_SCRIPT, xml, voice)
        elif shutil.which("espeak"):
            subprocess.run(["espeak", "-p", "90", "-s", "200", "--", text], check=False, timeout=30,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


# ---------------------------------------------------------------------------
# Sound effects, synthesised (no files)
# ---------------------------------------------------------------------------

RATE = 22050


def _note(freq: float, ms: int, shape: str = "triangle", volume: float = 0.35,
          drop: float = 0.0, rng=None) -> list[float]:
    """One note with a quick fade-out. drop: pitch falls by this fraction (drums)."""
    n = int(RATE * ms / 1000)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / n
        f = freq * (1 - drop * t)
        phase += f / RATE
        p = phase % 1.0
        if shape == "noise":
            v = rng.uniform(-1, 1)
        elif shape == "sine":
            v = math.sin(2 * math.pi * p)
        elif shape == "square":
            v = 1.0 if p < 0.5 else -1.0
        else:  # triangle: soft, like a music box
            v = 4 * abs(p - 0.5) - 1
        env = min(1.0, i / 80) * (1 - t) ** 1.5
        out.append(v * env * volume)
    return out


def _wav(samples: list[float]) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32000)) for s in samples))
    return buf.getvalue()


def _hz(midi: int) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def jingle(name: str) -> bytes:
    """WAV bytes for 'song_intro', 'song_outro' or 'rimshot' (ba-dum-tss)."""
    rng = random.Random(7)
    s: list[float] = []
    if name == "song_intro":
        for m in (72, 76, 79, 84):  # C E G C
            s += _note(_hz(m), 130)
    elif name == "song_outro":
        for m, ms in ((79, 130), (76, 130), (72, 130), (84, 500)):
            s += _note(_hz(m), ms)
    elif name == "rimshot":
        s += _note(190, 110, "sine", 0.6, drop=0.3) + [0.0] * int(RATE * 0.04)
        s += _note(140, 130, "sine", 0.6, drop=0.3) + [0.0] * int(RATE * 0.05)
        s += _note(0, 600, "noise", 0.25, rng=rng)
    else:
        raise ValueError(name)
    return _wav(s)


def play_sound(name: str) -> None:
    """Play a jingle and wait until it ends. Fails quietly."""
    try:
        data = jingle(name)
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(data, winsound.SND_MEMORY)
        elif shutil.which("aplay"):
            subprocess.run(["aplay", "-q", "-"], input=data, check=False, timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        pass


# ---------------------------------------------------------------------------
# Rendering to WAV (for the robot's speaker)
# ---------------------------------------------------------------------------

def _render_powershell(script: str, text: str, voice: str | None) -> bytes | None:
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        env = dict(os.environ, SESAME_SAY=text, SESAME_VOICE=voice or "", SESAME_OUT=path)
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            env=env, check=False, timeout=120,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        with open(path, "rb") as f:
            data = f.read()
        return data if len(data) > 44 else None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _render_espeak(text: str, *args: str) -> bytes | None:
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        subprocess.run(["espeak", *args, "-w", path, "--", text], check=False, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(path, "rb") as f:
            data = f.read()
        return data if len(data) > 44 else None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def concat_wavs(parts: list) -> bytes | None:
    """Join WAV files with the same format (others are skipped) into one."""
    frames, params = [], None
    for data in parts:
        if not data:
            continue
        try:
            with wave.open(io.BytesIO(data)) as w:
                p = (w.getnchannels(), w.getsampwidth(), w.getframerate())
                if params is None:
                    params = p
                if p == params:
                    frames.append(w.readframes(w.getnframes()))
        except (wave.Error, EOFError):
            continue
    if params is None:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(params[0])
        w.setsampwidth(params[1])
        w.setframerate(params[2])
        w.writeframes(b"".join(frames))
    return buf.getvalue()


def render_speech(text: str, voice: str | None = None) -> bytes | None:
    if not text:
        return None
    if sys.platform == "win32":
        return _render_powershell(_PS_RENDER, text, voice)
    if shutil.which("espeak"):
        return _render_espeak(text)
    return None


def render_song(lines: list[str], tune: str = "happy", voice: str | None = None) -> bytes | None:
    """The whole song with its jingles, as one WAV."""
    if not lines:
        return None
    if sys.platform == "win32":
        song = _render_powershell(_PS_XML_RENDER, song_xml(lines, tune), voice)
    elif shutil.which("espeak"):
        rate, notes, _gap = TUNES.get(tune, TUNES["happy"])
        song = concat_wavs([_render_espeak(line, "-p", str(50 + 4 * notes[(2 * i) % len(notes)]),
                                           "-s", str(165 + 10 * rate)) for i, line in enumerate(lines)])
    else:
        song = None
    if song is None:
        return None
    return concat_wavs([jingle("song_intro"), song, jingle("song_outro")])


def render_laugh(voice: str | None = None, rng=random) -> bytes | None:
    text = rng.choice(LAUGHS)
    if sys.platform == "win32":
        xml = f'<pitch absmiddle="8"><rate absspeed="3">{escape(text)}</rate></pitch>'
        return _render_powershell(_PS_XML_RENDER, xml, voice)
    if shutil.which("espeak"):
        return _render_espeak(text, "-p", "90", "-s", "200")
    return None


# ---------------------------------------------------------------------------
# Clips to keep on the robot (clips.py): small, mono, trimmed and loud enough
# ---------------------------------------------------------------------------

CLIP_RATE = 11025  # plenty for a voice on a small speaker; half the space of 22 kHz


def to_clip(data: bytes | None, rate: int = CLIP_RATE, max_seconds: float = 8.0) -> bytes | None:
    """Mono 16-bit WAV at `rate`, silence trimmed from both ends, loudness evened out."""
    if not data:
        return None
    try:
        with wave.open(io.BytesIO(data)) as w:
            channels, width, src_rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
            raw = w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return None
    if width != 2 or not raw:
        return None
    pcm = array.array("h")
    pcm.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder == "big":
        pcm.byteswap()
    if channels > 1:
        pcm = array.array("h", (sum(pcm[i:i + channels]) // channels
                                for i in range(0, len(pcm) - channels + 1, channels)))
    # Trim quiet ends, keeping 40 ms.
    loud = [i for i in range(len(pcm)) if abs(pcm[i]) > 400]
    if not loud:
        return None
    pad = src_rate * 40 // 1000
    pcm = pcm[max(0, loud[0] - pad): loud[-1] + pad]
    # Resample (linear) and limit the length.
    n_out = min(int(len(pcm) * rate / src_rate), int(rate * max_seconds))
    step = src_rate / rate
    out = []
    for i in range(n_out):
        x = i * step
        j = int(x)
        a = pcm[j]
        b = pcm[j + 1] if j + 1 < len(pcm) else a
        out.append(a + (b - a) * (x - j))
    peak = max((abs(v) for v in out), default=0)
    gain = min(4.0, 29000 / peak) if peak else 1.0
    fade = min(len(out) // 2, rate // 100)  # 10 ms: no click at the ends
    for i in range(fade):
        out[i] *= i / fade
        out[-1 - i] *= i / fade
    res = array.array("h", (int(max(-32767, min(32767, v * gain))) for v in out))
    if sys.byteorder == "big":
        res.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(res.tobytes())
    return buf.getvalue()


def silence(ms: int, rate: int = CLIP_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * (rate * ms // 1000))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Where the sound comes out
# ---------------------------------------------------------------------------

class PcSpeaker:
    """The PC's own speakers."""
    name = "the PC speakers"

    def __init__(self, voice: str | None = None):
        self.voice = voice

    def speak(self, text: str) -> None:
        speak(text, self.voice)

    def sing(self, lines: list[str], tune: str) -> None:
        play_sound("song_intro")
        sing(lines, tune, self.voice)
        play_sound("song_outro")

    def laugh(self) -> None:
        laugh(self.voice)

    def sound(self, name: str) -> None:
        play_sound(name)


class RobotSpeaker:
    """The robot's own speaker: sound is rendered here and streamed to it.
    If that fails, the PC speakers take over so nothing is lost."""

    name = "the robot's speaker"

    def __init__(self, robot, voice: str | None = None, stop_event=None, fallback=None, log=print):
        self.robot = robot
        self.voice = voice
        self.stop_event = stop_event
        self.fallback = fallback or PcSpeaker(voice)
        self.log = log
        self._warned = False

    def _play(self, data: bytes | None, fallback) -> None:
        from .robot import RobotError
        if data is None:
            fallback()
            return
        try:
            self.robot.play_wav(data, self.stop_event)
        except RobotError as e:
            if not self._warned:
                self.log(f"   ! {e}; using the PC speakers")
                self._warned = True
            fallback()

    def speak(self, text: str) -> None:
        self._play(render_speech(text, self.voice), lambda: self.fallback.speak(text))

    def sing(self, lines: list[str], tune: str) -> None:
        self._play(render_song(lines, tune, self.voice), lambda: self.fallback.sing(lines, tune))

    def laugh(self) -> None:
        self._play(render_laugh(self.voice), self.fallback.laugh)

    def sound(self, name: str) -> None:
        self._play(jingle(name), lambda: self.fallback.sound(name))


def list_voices() -> list[str]:
    if sys.platform != "win32":
        return []
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_LIST_VOICES],
            capture_output=True, text=True, timeout=30, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]
