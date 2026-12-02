# Step by Step: a Talking Sesame

Everything in one place, from the shopping list to a robot that chats, tells jokes and talks
from its own speaker. It is written for a hand-wired **Lolin S2 Mini** build with a 3D printer,
PLA and a precision screwdriver set already at home, and a **Windows PC** with an NVIDIA graphics
card for Sesame Brain.

The detailed photo guides stay where they are; this page tells you which one to follow when,
and adds the extra steps (speaker, firmware 2.2, Sesame Brain).

| Part | What you do | Time |
|---|---|---|
| [1. Buy](#1-what-to-buy) | Order the parts | 1 evening |
| [2. While you wait](#2-while-the-parts-arrive) | Print, install the PC software, try Sesame Brain without a robot | 2-3 evenings (printing runs alone) |
| [3. Test on the bench](#3-test-the-electronics-on-the-bench) | Flash the board, check the screen and speaker before anything is closed | 1 hour |
| [4. Wire](#4-wire-it) | Build the harness, add the speaker | 1 session |
| [5. Assemble and calibrate](#5-assemble-and-calibrate) | Motors, joints, covers | 1-2 sessions |
| [6. Final firmware and Wi-Fi](#6-final-firmware-and-home-wi-fi) | Flash firmware 2.2, put the robot on your home Wi-Fi | 30 min |
| [7. Sesame Brain](#7-sesame-brain-on-the-pc) | Chat, voice, jokes, copy-me | 30 min |
| [8. Without the PC](#8-sounds-for-when-the-pc-is-off) | Save voice clips on the robot | 5 min |
| [9. Every day](#9-every-day-use) | How the family uses it | |

---

## 1. What to buy

Prices are estimates for France (Amazon.fr and AliExpress, VAT included), not live prices:
expect ±20%. AliExpress takes 1-4 weeks; Amazon is fast but often sells multipacks.

### Robot parts

| ✓ | Item | Qty | AliExpress | Amazon.fr |
|---|---|---|---|---|
| ☐ | **MG90S metal-gear servo, 180° version** ⚠️ | 8 (buy 10) | 15-20 € | 25-35 € |
| ☐ | 0.96" SSD1306 I2C OLED screen, 128×64 | 1 | 2-3 € | 6-8 € |
| ☐ | Lolin / WeMos **ESP32-S2 Mini** | 1 | 3-5 € | 8-12 € |
| ☐ | Buck converter, 5 V / **3 A continuous** (Mini560 or XL4015 type) | 1 | 2 € | 6-10 € |
| ☐ | Protoboard, about 5×7 cm | 1 | 1-2 € | 5-8 € (pack) |
| ☐ | Male pin headers, 2.54 mm | 8× 3 pins | 1 € | 4-6 € (pack) |
| ☐ | KCD1 mini rocker switch, 2 pins | 1 | 1-2 € | 5-7 € (pack) |
| ☐ | Silicone wire 22 AWG (power) | 1 kit | 4-6 € | 10-15 € |
| ☐ | Silicone wire **30 AWG** (signals; thicker wire won't fit) | 1 kit | 3-5 € | 8-12 € |
| ☐ | Heat-shrink assortment | 1 | 2-3 € | 6-10 € |
| ☐ | Small zip ties | 1 pack | 1-2 € | 3-5 € |
| ☐ | XH2.54 2-pin pigtail (battery plug) | 1-2 | 1-2 € | 5-7 € (pack) |
| ☐ | M2×5 mm self-tapping screws (~40) + M2.5×5 mm machine screws (10) | 1 assortment | 4-6 € | 10-15 € |
| | **Subtotal** | | **≈ 50-70 €** | **≈ 100-130 €** |

⚠️ The servos **must be the 180° version**. The 360° "continuous rotation" MG90S looks identical and won't work.

### The speaker (new)

| ✓ | Item | Qty | Price |
|---|---|---|---|
| ☐ | **MAX98357A I2S amplifier board** (Adafruit #3006 at Kubii / Gotronic, or a clone) | 1 | 3-8 € |
| ☐ | **Small speaker, 8 Ω, 1-3 W, 28-40 mm** (28 mm fits most easily) | 1 | 2-6 € |
| ☐ | 470 µF capacitor, 10 V or more (optional: stops resets on loud sounds) | 1 | < 1 € |
| | **Subtotal** | | **≈ 5-15 €** |

### Optional

| ✓ | Item | Why | Price |
|---|---|---|---|
| ☐ | Bambu Lab 14500 7.4 V 800 mAh battery + its charger | Cordless. Check bambulab.com for EU stock. Without it, run the robot from a USB-C charger (5 V / 3 A) | 20-30 € |
| ☐ | Resistors 100 kΩ and 33 kΩ | Battery level on the web page, "please charge me" clip, automatic rest when empty | < 1 € (or a 5-10 € assortment) |
| ☐ | USB-C charger 5 V / 3 A and a good USB-C cable | Tethered power and flashing (you probably have one) | 0-20 € |
| ☐ | Webcam with a built-in microphone, for the PC | Talking to Sesame by voice, and copy-me (a headset or USB mic also works for voice) | 25-40 € |

### Tools (only those you don't have)

You already have the printer, PLA and the iFixit set (its PH0/PH00 bits fit the M2/M2.5 screws).

| ✓ | Tool | Price |
|---|---|---|
| ☐ | Soldering iron (basic kit, or a Pinecil) | 20-40 € |
| ☐ | Leaded solder 0.6-0.8 mm | 8-12 € |
| ☐ | Flux pen | 5-8 € |
| ☐ | Desoldering wick or pump | 4-6 € |
| ☐ | Flush cutters | 6-10 € |
| ☐ | Multimeter (to set the buck converter to 5.1 V and check for shorts) | 10-20 € |
| | **Subtotal** | **≈ 55-95 €** |

### Totals

| | AliExpress parts | Amazon.fr parts |
|---|---|---|
| Robot + speaker, on a USB-C charger | **≈ 55-85 €** | **≈ 105-145 €** |
| + battery and charger | ≈ 75-115 € | ≈ 125-175 € |
| + tools you don't have | + 55-95 € | + 55-95 € |

**Buying tips:** servos and screen are where AliExpress saves most; wire, screws and tools are
fine from Amazon.fr. Ordering from one AliExpress seller (or "Choice" items) keeps the shipping
and the EU small-parcel charge down. Avoid the tiny MP1584 buck converters: they can't feed
eight servos.

---

## 2. While the parts arrive

### 2.1 Print the parts

Follow [hardware/printing/README.md](../../hardware/printing/README.md): 11 parts, PLA, 8-10%
infill, 2 walls, honeycomb. The joints, internal frame and bottom cover need no supports; the
top cover does (the **Enclosed v91** style is recommended). About 150-250 g of filament.

### 2.2 Get the code onto your PC

On GitHub, open the repository on the branch with all the new work
(`claude/amazing-babbage-0ke14i`, or `main` once it is merged), then **Code → Download ZIP**
and unzip it, for example to `Documents\Sesame`.

### 2.3 Install the robot tools (Arduino)

1. Install **Arduino IDE 2** from arduino.cc, or in a terminal: `winget install ArduinoSA.IDE.stable`
2. **File → Preferences → Additional boards manager URLs**, add:
   `https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json`
3. **Tools → Board → Boards Manager**: install **esp32 by Espressif Systems**.
4. **Tools → Manage Libraries**: install **ESP32Servo version 3.0.9** (pick that version
   exactly, newer ones have a bug that moves the wrong servos), **Adafruit SSD1306** and
   **Adafruit GFX Library**.
5. Make the sketch folder: create a folder named exactly `sesame-firmware-main` and copy into it
   `firmware\sesame-firmware-main.ino` and **every `.h` file** from the `firmware` folder.
   (Arduino wants the folder named like the `.ino`.)

### 2.4 Install Sesame Brain on the PC

Follow [brain/README.md, "Setup on Windows"](../../brain/README.md#setup-on-windows); in short:

1. Python: `winget install Python.Python.3.12`
2. Ollama: `winget install Ollama.Ollama`, then `ollama pull gemma3:4b` (3.3 GB, once)
3. In a terminal in the `brain` folder, for voice input on your RTX 3070 and copy-me:
   ```
   py -m pip install -r requirements-voice.txt
   py -m pip install -r requirements-gpu.txt
   py -m pip install -r requirements-camera.txt
   ```
4. **Try it now, without the robot:** `py -m sesame_brain --dry-run`. Type *"tell me a joke"*
   or `/song about cats`: Sesame answers through the PC speakers and prints the moves it
   would do. A good first activity with the kids while the parts are on their way.

---

## 3. Test the electronics on the bench

Before soldering everything into the robot, check the board, the screen and the speaker with
short wires (or a breadboard). It is much easier to fix things now.

1. **Turn the speaker on in the firmware.** In your `sesame-firmware-main` folder, open
   `board-config.h` and change the speaker lines to:
   ```cpp
   #define SPEAKER_BCLK_PIN   7
   #define SPEAKER_LRC_PIN    9
   #define SPEAKER_DIN_PIN    11
   ```
   (`BOARD_S2_MINI 1` is already selected.)
2. **Connect** the screen (SDA → GPIO 33, SCL → GPIO 35, VCC → 3.3 V, GND) and the amplifier:

   | Amplifier pin | S2 Mini |
   |---|---|
   | VIN | 5V (VBUS) |
   | GND | GND |
   | BCLK | GPIO 7 |
   | LRC | GPIO 9 |
   | DIN | GPIO 11 |
   | GAIN, SD | not connected |
   | + / − | the speaker's two wires |

3. **Flash:** open `sesame-firmware-main.ino`, then **Tools**:
   - **Board:** LOLIN S2 Mini
   - **USB CDC On Boot:** Enabled
   - **Partition Scheme:** Default 4MB with spiffs (this is where voice clips are kept)
   - **Port:** the S2 Mini's COM port. If none appears: hold the **0** button, press and
     release **RST**, release **0**, and pick the new port.

   Click **Upload** (→). If it doesn't compile, see [Troubleshooting](#troubleshooting).
4. **Check:**
   - The speaker **chirps** at start-up, and the screen lights up.
   - **Tools → Serial Monitor** at 115200 baud: type `beep`, then `sound giggle`, `sounds`,
     `vol 40`.
   - The robot's Wi-Fi `Sesame-Controller` appears. Its password scrolls across the screen
     after 30 seconds (or type `wifi` in the Serial Monitor).

---

## 4. Wire it

1. Follow the **S2 Mini** section of the [Wiring Guide](../wiring-guide/README.md): power and
   ground rails on the protoboard, the eight servo headers, the screen, the switch. If you use
   a battery, set the buck converter to **5.1 V** with the multimeter *before* connecting it.
2. **Add the speaker** to the same harness (same pins as on the bench): amplifier **VIN** and
   **GND** on the protoboard's 5 V and ground rails, **BCLK / LRC / DIN** on GPIO **7 / 9 / 11**
   with 30 AWG wire. If you bought the 470 µF capacitor, solder it across the amplifier's VIN
   and GND (the stripe is the − side, to GND). Keep the speaker wires away from the servo wires.
3. **Battery level (optional):** battery + (after the switch) → 100 kΩ → GPIO **3**, and
   GPIO 3 → 33 kΩ → GND. Then set `#define BATTERY_ADC_PIN 3` in `board-config.h`.

---

## 5. Assemble and calibrate

Follow the [Build Guide](../build-guide/README.md) phases 3 and 4, then **Calibrating**:

1. Pre-load the hip joints with their horns, slide the leg shells onto their motors, put the
   switch and screen into the top cover.
2. Mount the four side motors in the internal frame and the electronics in the cavity
   (notch = front, USB port = back).
3. **Fit the speaker:** a 28 mm speaker tucks in beside the electronics. Fix it with hot glue
   or double-sided foam tape, facing a gap in the shell so the sound can get out (or drill a
   few 2 mm holes in the top cover above it). Hot glue or tape also holds the small amplifier
   board; make sure its pins can't touch anything metal.
4. **Calibrate with the joints off** (the motor shafts must turn freely): flash
   `firmware/debugging-firmware/sesame-motor-tester.ino` and follow
   [motor-testing/README.md](../../motor-testing/README.md): test each motor, then `REST` and
   `STAND` to fit the hip and leg joints at the right angles. Screw them on only when Rest and
   Stand both look right.
5. Route the wires in the channels underneath, zip-tie them into two bundles, close the top
   and bottom covers.

---

## 6. Final firmware and home Wi-Fi

1. Flash `sesame-firmware-main` again (same settings as in step 3, with the speaker pins and,
   if fitted, `BATTERY_ADC_PIN`). The robot chirps when it starts.
2. **Fine calibration:** connect a phone to `Sesame-Controller`, a page opens (or go to
   `http://192.168.4.1`). Tap **Stand**. If a leg isn't quite straight, nudge it in
   **Settings → Calibration** and **Save**: it is stored on the robot.
3. **Home Wi-Fi:** **Settings → Wi-Fi**, scan, pick your network (2.4 GHz), enter the password,
   tick **Remember this network**. The screen then shows the robot's address on your home
   network. Your PC and phones now reach it at `http://sesame-robot.local` (or that IP address).
   Tip: in your internet box (Freebox, Livebox, Bbox...) give the robot a fixed IP address
   ("DHCP reservation") so the address never changes, and bookmark it on the kids' tablet.
4. **Try the Sounds panel** on the web page: a button for every robot noise. Tricks started
   from the page now make their own noise (Wave says hello, Dance gets excited...).

Later firmware updates can go over Wi-Fi: in Arduino IDE, **Tools → Port** shows
`sesame-robot` as a network port; the password is the robot's Wi-Fi password.

---

## 7. Sesame Brain on the PC

1. Open `brain\start.bat` in Notepad and set what you want (the defaults are fine):
   - `SESAME_ROBOT=sesame-robot.local` (or the robot's IP address)
   - `SESAME_LISTEN=1` for hands-free ("Sesame, do a dance!"), or `SESAME_TALK=1` for
     push-to-talk (press Enter, then speak)
   - `SESAME_AGE=7` for the kids' age, `SESAME_INTERNET=0` / `1` for Wikipedia and weather
2. Double-click `start.bat`. You should see *"Robot found"* and *"Sesame talks through the
   robot's own speaker"*.
3. Try: *"Hello Sesame!"*, *"tell me a joke"*, *"sing a song about dinosaurs"*,
   *"do a push-up"*, *"copy me"* (webcam), *"invent a new dance"*. Typing `/help` lists the
   commands. Saying or typing **stop** always stops the robot.
4. `/volume 50` sets the robot's volume.

---

## 8. Sounds for when the PC is off

The conversation needs the PC (the AI and the voice run there), but the robot can keep a
minute of short phrases of its own. With the robot on and the PC on the same Wi-Fi, in a
terminal in the `brain` folder:

```
py -m sesame_brain --install-clips
```

It records about 20 phrases with the Windows voice and saves them on the robot: a hello at
start-up, a phrase for each trick ("Hi there!", "Let's dance!", "Thank you, thank you!"...), a
giggle, three jokes, "Good night!", and "Please charge my battery!" when the battery gets low.

Make your own while chatting with Sesame Brain:
- `/clip wave Hello Emma! Hello Lucas!` (named after a trick: said during that trick)
- `/clip bedtime Time for bed, sleepyheads!` (any other name: gets its own button)
- `/clips` shows what's saved and how much room is left; `/clip delete bedtime` removes one.

You can also upload any WAV file from the web page: **Settings → Speaker → Save a voice clip**.

---

## 9. Every day use

| | PC on, Sesame Brain running | PC off |
|---|---|---|
| Control | Talk or type to Sesame | Web page on a phone or tablet |
| Moves | Asks for any move or invents new ones | All tricks and learned moves, the D-pad to walk |
| Voice | Full conversation, jokes, songs, stories, from the robot | Saved clips: with tricks and from the **Sounds** buttons |
| Noises | Joke drum, giggles, songs | Robot noises with tricks and from the **Sounds** buttons |

- **Off switch:** the rocker switch (battery), or unplug the USB-C charger.
- **Charging:** only with the battery's own charger, with a grown-up around, never overnight
  unattended. The robot says "please charge my battery" and lies down by itself when it is
  nearly empty (with the battery wiring of step 4).
- **Too loud / too quiet:** the slider in Settings → Speaker, `/volume`, or `vol 40` over USB.
- **Quiet tricks:** untick **Sounds with moves** in Settings.

---

## Troubleshooting

| Problem | Try |
|---|---|
| No COM port in Arduino IDE | Another USB cable (many are charge-only). Hold **0**, tap **RST**, release **0** |
| Compile errors about I2S or servos | Boards Manager: install esp32 version **2.0.17** instead of the newest. Check ESP32Servo is 3.0.9 |
| No chirp at start-up | Pins in `board-config.h`, VIN on 5 V (not 3.3 V), speaker on the + / − terminals. Serial Monitor says "Speaker ready" or why not |
| Robot restarts when it talks and moves | Lower the volume, fit the 470 µF capacitor, use a stronger 5 V / 3 A supply, raise **Motor Current Delay** in Settings |
| `sesame-robot.local` not found | Use the IP address shown on the robot's screen (`--robot 192.168.1.42` or in `start.bat`), or install Bonjour on Windows |
| "Not enough room" when saving clips | Delete clips you don't use (`/clips`, `/clip delete ...`). Check the partition scheme is "Default 4MB with spiffs" |
| Sesame Brain answers but the robot doesn't move | Robot and PC on the same Wi-Fi? `/status` shows what the robot is doing |
| A leg is a bit off | Settings → Calibration on the web page |

More: [firmware/README.md](../../firmware/README.md) (all robot features and the API) and
[brain/README.md](../../brain/README.md) (everything Sesame Brain does).
