"""Speaking, singing and little sound effects through the PC's speakers.

This is a stand-in until the robot has its own speaker. On Windows it uses the
built-in offline voices, so nothing needs to be installed.

Singing: the Windows voice can change its pitch word by word, so each word of
a lyric line gets the next note of a short tune. It sounds like a cheerful
robot singing, which is exactly what Sesame is. Jingles and the joke drum
are generated here (no sound files needed).
"""

from __future__ import annotations

import io
import math
import os
import random
import shutil
import struct
import subprocess
import sys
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
