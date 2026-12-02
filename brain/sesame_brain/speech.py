"""Speaking replies out loud through the PC's speakers.

This is a stand-in until the robot has its own speaker. On Windows it uses the
built-in offline voices (System.Speech), so nothing needs to be installed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

_PS_SCRIPT = (
    "Add-Type -AssemblyName System.Speech;"
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "if ($env:SESAME_VOICE) { $s.SelectVoice($env:SESAME_VOICE) };"
    "$s.Rate = 1;"
    "$s.Speak($env:SESAME_SAY)"
)

_PS_LIST_VOICES = (
    "Add-Type -AssemblyName System.Speech;"
    "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() |"
    " ForEach-Object { $_.VoiceInfo.Name + '  (' + $_.VoiceInfo.Culture + ')' }"
)


def available() -> bool:
    return sys.platform == "win32" or shutil.which("espeak") is not None


def speak(text: str, voice: str | None = None) -> None:
    """Say `text` and return when finished. Fails quietly: speech is optional."""
    if not text:
        return
    try:
        if sys.platform == "win32":
            # The text goes through an environment variable, never into the
            # script itself, so nothing the model says can run as a command.
            env = dict(os.environ, SESAME_SAY=text, SESAME_VOICE=voice or "")
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
                env=env, check=False, timeout=60,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        elif shutil.which("espeak"):
            subprocess.run(["espeak", "--", text], check=False, timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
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
