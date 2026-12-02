# Sesame Brain

Talk with your Sesame robot through a small AI model that runs **on your own PC**.
By default nothing is sent to the internet.

```
You: Sesame, can you dance for me?
Sesame: Watch my moves!              (talking face, then it dances)
You: Make up a new dance called robot boogie!
Sesame: Ooh, here's my robot boogie! (designs it, saves it on the robot, does it)
You: Copy me!                        (the webcam watches your arms; Sesame copies them)
You: Tell me a joke!
Sesame: What do you call a dog magician? ... A labracadabrador!   (ba-dum-tss)
```

Type or speak a sentence. The model picks a short reply, an emotion for the face and up
to five moves. The program speaks the reply (from the robot's own speaker if it has one,
otherwise the PC's speakers), shows the faces on the robot and runs the moves.

What it can do:
- **Chat and move**: a real back-and-forth conversation, with all the robot's tricks, walking and faces.
- **Jokes, riddles, songs and stories**: funny, silly and always kid-friendly.
- **Talks from the robot itself**: with a small speaker added to the robot (about 10 €, see below),
  and keeps a few phrases, jokes and noises on the robot for when the PC is off.
- **Voice input**: hands-free with "Sesame, ...", through the robot's own microphone (or one on
  the PC). Whisper runs on your PC.
- **Copy me**: the robot's camera (or the PC's webcam) follows your arms, and Sesame copies them
  with its front legs.
- **The PC can be in another room**: with the robot's eyes and ears (a 15-25 € camera +
  microphone board on the robot), the kids play where the robot is.
- **Invent moves**: "make up a move" creates a new move from safe poses, saves it on the
  robot, and Sesame remembers it from then on (up to 16).
- **Internet (optional, off by default)**: look things up on Wikipedia and check the weather.

Needs robot firmware 2.0 (in `firmware/`) for walking with a timer, copy-me and new moves.
Older firmware still works for chatting and the built-in tricks.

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
4. **Optional extras** (in a terminal in this `brain` folder):
   ```
   py -m pip install -r requirements-voice.txt
   py -m pip install -r requirements-gpu.txt
   py -m pip install -r requirements-camera.txt
   ```
   The first is for voice input, the second makes it faster on your RTX graphics card
   (it works on the CPU without it), the third is for copy-me.
5. **Connect the robot.** Pick one:
   - **On your home Wi-Fi (recommended).** Open the robot's web page, choose your network in
     the Wi-Fi section and tick **Remember this network**. The robot is then reachable at
     `sesame-robot.local`. (Or set `NETWORK_SSID`/`NETWORK_PASS` in the firmware.)
   - **On the robot's own Wi-Fi.** Connect the PC to `Sesame-Controller` and use the address
     `192.168.4.1`. The password is shown on the robot's screen. Ollama runs on your PC, so
     chatting still works without internet.
6. **Start it:** double-click `start.bat`, or in a terminal in this folder:
   ```
   py -m sesame_brain
   ```
   Turn voice input and the internet on or off at the top of `start.bat`.

If `sesame-robot.local` isn't found, use the IP address that scrolls across the robot's
screen: edit it in `start.bat`, or run `py -m sesame_brain --robot 192.168.1.42`.

**No robot yet?** Run `py -m sesame_brain --dry-run`. The moves are printed instead.

## Conversation, jokes, songs and stories

Sesame is playful and a bit silly: it answers with a funny twist, loves puns and robot jokes,
remembers what you told it earlier in the conversation (the last 10 exchanges), and often asks
a question back so the conversation keeps going.

- **Jokes**: *"tell me a joke"*. Sesame says the set-up, pauses with a thinking face, then the
  punchline, a "ba-dum-tss" and sometimes a giggle. It picks from a book of clean classic jokes
  (`sesame_brain/jokes.py`, add your own!) without repeating itself, or makes up new ones.
  Knock-knock jokes go back and forth, one line at a time.
- **Riddles**: *"ask me a riddle"*. Sesame keeps the answer secret and waits for your guess.
  Say *"I give up"* to hear it.
- **Songs**: *"sing a song about dinosaurs"*. Sesame makes up short rhyming lyrics and sings them
  in its robot voice (each word on a note of a little tune: happy, lullaby, march, silly or
  robot), with a jingle before and after, while dancing. It only sings songs it makes up or old
  nursery rhymes.
- **Stories**: *"tell me a story about a brave snail"*: a short, gentle story with a happy ending.

Shortcuts: `/joke`, `/riddle`, `/song about cats`, `/story about space`.

Kid-friendly by design: the instructions to the model rule out anything scary, rude, gross or
grown-up and keep jokes kind. As a safety net, every reply, punchline and song line is checked
against a list of words (`sesame_brain/safety.py`; add your own to `EXTRA_WORDS`), and a reply
that fails is replaced by "Oops, my circuits got tangled! Want to hear a joke instead?". Use
`--age 5` (or `SESAME_AGE` in `start.bat`) for simpler words, or `--age 10` for older kids.

## The robot's own speaker

Add a tiny amplifier and speaker to the robot (parts, wiring and setup in
[firmware/README.md, "Speaker"](../firmware/README.md#speaker-optional)) and Sesame talks,
sings, giggles and plays its joke drum from its own body. Nothing to configure here: when the
robot reports a speaker, Sesame Brain uses it.

The voice is still made on the PC (same Windows voices, `--voice` still works), turned into a
sound file and streamed to the robot over Wi-Fi, which plays it while it keeps moving, so it
can sing and dance at the same time. Saying or typing "stop" also stops it talking.

- `/volume 40` sets the robot speaker's volume (saved on the robot).
- `--speaker pc` keeps using the PC speakers; `--speaker robot` asks for the robot's (and says
  so if it has none). Also `SESAME_SPEAKER` in `start.bat`.
- If sending sound to the robot fails, that sentence comes out of the PC instead.

### When the PC is off

Talking needs the PC, but the robot keeps a few sounds of its own (firmware 2.2): robot noises
with each trick started from its web page, and **voice clips saved on the robot**. Record a
starter set once, with the robot on and this PC on the same Wi-Fi:

```
py -m sesame_brain --install-clips
```

It records about 20 short phrases with the Windows voice and copies them to the robot (a
minute or two): a hello at start-up, a phrase for each trick ("Hi there!" when it waves,
"Let's dance!"...), a giggle, three jokes, "good night", and "please charge my battery" when the
battery gets low. Then, with the PC off, the robot says them from its web page (**Sounds**
buttons, and with the tricks). While chatting:

- `/clips` lists what is on the robot and how much room is left (about a minute of voice).
- `/clip wave Hello Emma!` records your own phrase. Name it after a trick to hear it during
  that trick, or anything else (`/clip bedtime Time for bed, sleepyhead!`) for a button.
- `/clip delete bedtime` removes one; `/sound giggle` plays a noise or clip on the robot.

## The PC in another room: the robot's eyes and ears

With the **Sesame Head** on the robot (a XIAO ESP32S3 Sense: camera, microphone and Wi-Fi in
21×17 mm; parts, flashing and mounting in
[firmware/sesame-head/README.md](../firmware/sesame-head/README.md)), the kids never need to
come near the PC:

- Sesame listens through **the robot's microphone**. Hands-free listening turns on by itself:
  *"Sesame, tell me a joke!"*
- **Copy-me** uses the robot's camera.
- It answers from the robot's speaker.

Sesame Brain finds the head at `sesame-head.local` when it starts. With `SESAME_WAIT=1` (the
default in `start.bat`), it waits for the robot if it is switched off. It then keeps running:
when the robot is switched off and on again, it reconnects by itself.

**Leave it running on the PC:**
1. Press Win+R, type `shell:startup`, Enter. Put a shortcut to `start.bat` in that folder: Sesame
   Brain then starts when you log in.
2. Windows Settings > System > Power: set "Make my device sleep after" to **Never** (at least
   when plugged in), or the PC goes to sleep and Sesame stops answering. The screen can still
   turn off.
3. Optional, so it survives a reboot without anyone logging in: Settings > Accounts > Sign-in
   options, automatic sign-in (only if the PC is in a safe place).

When the PC is off, the robot still has its noises and saved phrases
([When the PC is off](#when-the-pc-is-off)).

## Talking to Sesame

**Push-to-talk** (`--talk`, or `SESAME_TALK=1` in `start.bat`): press Enter on an empty line,
speak, then stop. Recording ends by itself when you pause. Typing still works.

**Hands-free** (`--listen`, or `SESAME_LISTEN=1`; on by itself with the robot's microphone):
Sesame listens all the time. Start with its
name: *"Sesame, do a push-up!"*. Saying just *"Sesame"* makes it answer "Yes?". Right after it
answers, you can reply without its name for a few seconds (15 seconds after a question or a
riddle), so a real conversation works without repeating "Sesame" each time.

**Saying "stop" always stops the robot** in hands-free mode, even during a move, copy-me, or
without the name.

Speech recognition uses Whisper (`small.en`, downloaded once, about 500 MB) on the graphics
card if `requirements-gpu.txt` is installed, else on the processor. For kids' voices,
`--whisper-model medium.en` is more accurate (1.5 GB, still fast on an RTX 3070). The
microphone isn't recorded while Sesame speaks, so it doesn't answer itself. No audio leaves
your home network.

Microphone problems: with the robot's microphone, check the level meter on
`http://sesame-head.local` and `MIC_GAIN` ([head README](../firmware/sesame-head/README.md)).
With a PC microphone: `py -m sesame_brain --list-mics`, then `--mic 3` (this also makes Sesame
Brain use the PC's microphone instead of the robot's), and check that the mic is allowed in
Windows Settings > Privacy & security > Microphone.

## Copy me

Say or type *"copy me"* (or `/copyme`). Sesame watches through the robot's camera if it has
one, or else the PC's webcam (a window on the PC shows what it sees). Stand back (2-3 m from the
robot's camera) so your arms and shoulders are in the picture:

- **Raise one arm**: Sesame shifts onto three legs and lifts the matching front leg, as high as your arm.
- **Raise both arms**: Sesame sits up and lifts both front legs.
- **Arms down**: Sesame stands.

It works like a mirror (your right arm moves the leg on your right as you face the robot);
`--no-mirror` swaps that. It ends after a minute, when you press **Q** in the window, or say
"stop". The pose tracking model (6 MB) downloads once from Google's MediaPipe site; the video
stays on the PC.

## Invented moves

Ask Sesame to *"invent a new dance"*, *"make up a move called zoomies"*, or type
`/invent a sleepy stretch`. The model chains poses taken from Sesame's own tricks (so they are
balanced and safe; the robot also clamps every joint), the move is saved on the robot with a
description, and Sesame can do it again whenever someone asks, also from the robot's web page
(**My Moves**). `/moves` lists them, `/forget zoomies` deletes one. The robot holds up to 16.

## Internet (optional)

Off unless you start with `--internet` (or `SESAME_INTERNET=1` in `start.bat`), or type
`/internet on`. Sesame can then:
- look things up on **Simple English Wikipedia** (written for children and learners), falling
  back to English Wikipedia: *"how big is a blue whale?"*
- check the **weather** with Open-Meteo (free, no account): *"will it rain tomorrow?"*. Set
  your town with `--city Lyon` (or `SESAME_CITY` in `start.bat`).

Only the search words go out (like "blue whale" or "Lyon"), never the conversation. The model
first says "Let me check!", the program fetches the answer, and the model explains it in
simple words. Wikipedia isn't written for young children, so the model is told to keep it
child-friendly, but a grown-up nearby is a good idea when it's on.

## Commands while chatting

| Command | What it does |
|---|---|
| `/joke`, `/riddle` | Ask for a joke or a riddle |
| `/song [about ...]`, `/story [about ...]` | A song or a story, e.g. `/song about pizza` |
| `/moves` | List all moves (built-in and learned) and emotions |
| `/do forward 2` | Run a move directly (walking moves take a number of seconds) |
| `/face love` | Show a face |
| `/copyme [seconds]` | Copy me with the webcam |
| `/invent <idea>` | Make up a new move |
| `/forget <move>` | Delete a learned move |
| `/internet on` / `off` | Allow or block lookups |
| `/volume <0-100>` | The robot speaker's volume |
| `/sound <name>` | Play a robot noise or saved clip on the robot |
| `/clips` / `/clips install` | What the robot can say without the PC / record the starter set onto it |
| `/clip <name> <words>` / `/clip delete <name>` | Record your own phrase onto the robot / delete one |
| `/stop` | Stop moving and talking (Ctrl+C also stops the robot) |
| `/status` | Show what the robot is doing |
| `/reset` | Forget the conversation |
| `/quit` | Leave |

## Options

| Option | Default | |
|---|---|---|
| `--robot ADDRESS` | `sesame-robot.local` | Also `SESAME_ROBOT` |
| `--dry-run` | off | Work without a robot |
| `--wait-for-robot` | off (on in `start.bat`) | Wait for the robot if it is off, instead of starting without it (`SESAME_WAIT`) |
| `--head ADDRESS\|auto\|none` | `auto` | The robot's eyes and ears: `auto` looks for `sesame-head.local` (`SESAME_HEAD`) |
| `--head-key KEY` | | The head's `HEAD_KEY`, if set (`SESAME_HEAD_KEY`) |
| `--model NAME` | `gemma3:4b` | Any Ollama model. Bigger is smarter but slower |
| `--no-voice` | voice on | Don't speak replies |
| `--speaker auto\|robot\|pc` | `auto` | Where the voice comes from (`SESAME_SPEAKER`) |
| `--install-clips` | | Save the starter voice clips on the robot, then exit |
| `--list-voices` / `--voice NAME` | Windows default voice | e.g. `--voice "Microsoft Zira Desktop"` |
| `--talk` / `--listen` | off | Push-to-talk / hands-free (`SESAME_TALK`, `SESAME_LISTEN`) |
| `--wake-word WORD` | `sesame` | Name for hands-free mode |
| `--whisper-model NAME` | `small.en` | `base.en` (fastest), `small.en`, `medium.en`, `large-v3` |
| `--whisper-device` | `auto` | `cuda` (graphics card) or `cpu` |
| `--list-mics` / `--mic N` | default mic | |
| `--camera N` / `--no-camera` / `--no-mirror` | the robot's camera, else webcam 0 | Copy-me settings (`--camera N` uses a PC webcam) |
| `--internet` / `--city TOWN` | off | Lookups (`SESAME_INTERNET`, `SESAME_CITY`) |
| `--no-invent` | inventing on | Don't let Sesame make up moves |
| `--age N` | `7` | About how old the children are (`SESAME_AGE`) |

## How it stays safe for kids

- The model **can only choose** from the robot's moves and emotions. Ollama forces its answer
  into a fixed JSON format, and the program checks it again: unknown moves are dropped, walking
  is limited to 6 seconds (the robot also stops by itself), at most 5 moves per answer, replies
  are kept short.
- Invented moves are built only from poses copied from the built-in tricks, with limited speed
  and length; copy-me only moves the front legs between known-stable stances. The robot's
  firmware clamps every joint to a safe range on top of that.
- The system prompt (`sesame_brain/llm.py`) keeps Sesame friendly and child-appropriate, and
  tells it never to ask for personal details. Edit it to change Sesame's personality.
- Every reply, punchline and song line also goes through a word filter (`sesame_brain/safety.py`);
  a reply that fails is replaced and never kept in the conversation.
- Internet text is given to the model as reference, not as instructions, and only search
  words leave the PC.
- Replies are spoken by Windows' built-in offline voice. The text is passed to it as data,
  so nothing the model writes can run as a command.

## Files

| File | |
|---|---|
| `sesame_brain/robot.py` | Talks to the robot's JSON API, runs moves |
| `sesame_brain/llm.py` | System prompt, answer format, checks on what the model returns, move design |
| `sesame_brain/poses.py` | Safe poses for invented moves, and the robot's move format |
| `sesame_brain/voice.py` | Microphone, speech detection, Whisper, wake word |
| `sesame_brain/copyme.py` | Webcam pose tracking and the arms-to-legs mapping |
| `sesame_brain/internet.py` | Wikipedia and weather lookups |
| `sesame_brain/head.py` | The robot's microphone and camera over Wi-Fi |
| `sesame_brain/speech.py` | Speaks, sings and plays jingles, on the PC or the robot's speaker |
| `sesame_brain/clips.py` | Voice clips saved on the robot, for when the PC is off |
| `sesame_brain/jokes.py` | The joke and riddle book |
| `sesame_brain/safety.py` | The word filter on everything Sesame says |
| `sesame_brain/__main__.py` | The program |
| `tests/` | Run `py -m unittest -v` in this folder. No robot, Ollama, mic, webcam or internet needed |

Chatting uses only Python's standard library; the `requirements-*.txt` files are for the extras.

## Coming next

1. More with the robot's camera: "come here", "follow me", "what do you see?".
