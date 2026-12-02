# Sesame Brain

Chat with your Sesame robot through a small AI model that runs **on your own PC**.
Nothing is sent to the internet.

```
You: Can you dance for me?
Sesame: Watch my moves!          (robot shows a talking face, then dances)
```

Type a sentence. The model picks a short reply, an emotion for the face and up to five
moves. The program speaks the reply through the PC's speakers (until the robot has its
own speaker), shows the faces on the robot and runs the moves.

## Setup on Windows

1. **Install Python 3.12 or newer** from python.org (tick *Add python.exe to PATH*), or
   in a terminal:
   ```
   winget install Python.Python.3.12
   ```
2. **Install Ollama** from ollama.com/download, or:
   ```
   winget install Ollama.Ollama
   ```
   It runs in the background and uses your NVIDIA graphics card automatically.
3. **Download the model** (about 3.3 GB, one time only):
   ```
   ollama pull gemma3:4b
   ```
4. **Connect the robot.** Pick one:
   - **On your home Wi-Fi (recommended).** In `firmware/sesame-firmware-main.ino`, set
     `NETWORK_SSID`, `NETWORK_PASS` and `ENABLE_NETWORK_MODE true`, then flash the robot.
     The robot is then reachable at `sesame-robot.local`. Wi-Fi set up from the robot's web
     page also works, but the robot forgets it when switched off.
   - **On the robot's own Wi-Fi.** Connect the PC to `Sesame-Controller` (password
     `12345678`) and use the address `192.168.4.1`. Ollama is on your PC, so it still works
     without internet.
5. **Start it:** double-click `start.bat`, or in a terminal in this folder:
   ```
   py -m sesame_brain
   ```

If `sesame-robot.local` isn't found, use the IP address that scrolls across the robot's
screen: edit it in `start.bat`, or run `py -m sesame_brain --robot 192.168.1.42`.

**No robot yet?** Run `py -m sesame_brain --dry-run`. The moves are printed instead.

## Commands while chatting

| Command | What it does |
|---|---|
| `/moves` | List all moves and emotions |
| `/do forward 2` | Run a move directly (walking moves take a number of seconds) |
| `/face love` | Show a face |
| `/stop` | Stop moving (Ctrl+C also stops the robot) |
| `/status` | Show what the robot is doing |
| `/reset` | Forget the conversation |
| `/quit` | Leave |

## Options

| Option | Default | |
|---|---|---|
| `--robot ADDRESS` | `sesame-robot.local` | Also read from the `SESAME_ROBOT` environment variable |
| `--dry-run` | off | Work without a robot |
| `--model NAME` | `gemma3:4b` | Any Ollama model. Bigger is smarter but slower |
| `--no-voice` | voice on | Don't speak replies |
| `--list-voices` / `--voice NAME` | Windows default voice | e.g. `--voice "Microsoft Zira Desktop"` |

## How it stays safe for kids

- The model **can only choose** from the robot's existing moves and emotions. Ollama forces
  its answer into a fixed JSON format, and the program checks it again: unknown moves are
  dropped, walking is limited to 6 seconds, at most 5 moves per answer, replies are kept short.
- The system prompt (`sesame_brain/llm.py`) keeps Sesame friendly and child-appropriate, and
  tells it never to ask for personal details. Edit it to change Sesame's personality.
- Replies are spoken by Windows' built-in offline voice. The text is passed to it as data,
  so nothing the model writes can run as a command.

## Files

| File | |
|---|---|
| `sesame_brain/robot.py` | Talks to the robot's JSON API, runs moves, walks then stops |
| `sesame_brain/llm.py` | System prompt, answer format, checks on what the model returns |
| `sesame_brain/speech.py` | Speaks through the PC's speakers |
| `sesame_brain/__main__.py` | The chat program |
| `tests/` | Run `py -m unittest -v` in this folder. No robot or Ollama needed |

Only Python's standard library is used: no `pip install` needed.

## Coming next

1. Voice input: Whisper on the PC, with a microphone on the PC or on the robot.
2. Robot speaker: replies played on the robot itself.
3. Camera (XIAO ESP32S3 Sense): "come here", "follow me", "what do you see?".
4. New moves invented by the model and saved on the robot (needs a firmware update).
