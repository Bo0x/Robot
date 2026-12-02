# Sesame Robot Firmware

This document provides technical information on the firmware architecture, control logic, and hardware abstraction layers used in the Sesame Robot.

> [!NOTE]
> **Firmware 2.0** rebuilds the motion system without changing how the robot moves:
> - **Nothing blocks any more.** Stop works at any moment (also during tricks), new commands take over instantly, and the web page never freezes.
> - **Tricks are data** ([movement-sequences.h](movement-sequences.h)), and **new moves can be uploaded as JSON** and saved on the robot, with no reflashing ([Custom moves](#custom-moves)).
> - **Steerable walking:** any mix of speed and turn, with an optional duration so the robot stops by itself ([`/api/walk`](#walk-with-speed-and-turn)).
> - **Direct joint control** with safety limits ([`/api/joints`](#move-joints-directly)), used by Sesame Brain's "copy me" mode.
> - **Settings and servo calibration are saved** on the robot; Wi-Fi can be remembered if you choose to.
> - **Board selection** in one place ([board-config.h](board-config.h)), optional **battery monitoring**, **firmware updates over Wi-Fi**.
> - **2.1:** optional **speaker** ([Speaker](#speaker-optional)): the robot talks, sings and beeps by itself.
> - **Optional eyes and ears:** a camera and microphone board on the robot ([sesame-head](sesame-head/README.md)), so the PC can be in another room.
> - **2.2:** **sounds without the PC**: robot noises with moves, and voice clips saved on the robot ([Sounds without the PC](#sounds-without-the-pc)).
> - **Safer:** a unique Wi-Fi password per robot, every input range-checked, the robot keeps working if the screen fails.
>
> The walking gait and all tricks are the same as before: the host tests check the new gait against the original walking code, write for write.

<img width="80%" alt="sesame-firmware-preview" src="../docs/images/preview-firmware.png" />

## Table of Contents

- [How to Flash the Firmware](#how-to-flash-the-firmware)
- [Network Configuration](#network-configuration--connectivity)
- [API Reference](#api-reference)
  - [Legacy Web Endpoints](#legacy-web-endpoints)
  - [JSON API](#json-api-recommended-for-network-clients)
  - [Python Examples](#python-api-example)
  - [JavaScript Examples](#nodejsjavascript-example)
- [Advanced Integration Examples](#advanced-integration-examples)
  - [Voice Assistant Integration](#voice-assistant-integration)
  - [Home Automation](#home-automation-integration)
- [Idle Animation System](#idle-animation-system)
- [Firmware Architecture](#firmware-architecture)
- [Technical Implementation](#technical-implementation-overview)
- [Asset Pipeline &amp; Face Customization](#asset-pipeline--face-customization)
- [Hardware Abstraction Layer](#hardware-abstraction-layer-hal)

## How to Flash the Firmware

> [!NOTE]
> **Sesame Build Kit Users:** Your Distro Board V3 (and earlier V2) kits come pre-flashed with the latest firmware. You only need to flash firmware if you want to customize it or update to a newer version.

### Prerequisites

1. **Arduino IDE** (version 2.0 or higher recommended)
2. **ESP32 Board Support**: Install via Arduino IDE's Board Manager
   - Open Arduino IDE
   - Go to **File → Preferences**
   - Add to "Additional Board Manager URLs": `https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json`
   - Go to **Tools → Board → Boards Manager**
   - Search for "ESP32" and install "ESP32 by Espressif Systems" (v2.0.0 or higher)
3. **Required Libraries** (install via Library Manager):

- `ESP32Servo` **v3.0.9** (recommended)
- `Adafruit SSD1306`
- `Adafruit GFX Library`

> [!IMPORTANT]
> Use **ESP32Servo v3.0.9** for this project. Newer releases currently have a known issue where writing to one servo can affect multiple channels ([madhephaestus/ESP32Servo#103](https://github.com/madhephaestus/ESP32Servo/issues/103)).

### Flashing Steps

1. **Connect your board** via USB to your computer
2. **Open the firmware**:

   - Open [sesame-firmware-main.ino](sesame-firmware-main.ino) in Arduino IDE
   - Make sure you have it in a folder with the same name.
   - Also include all of the .h header files.
3. **Select your board**:

   - Go to **Tools → Board**
   - For Lolin S2 Mini: Select "LOLIN S2 Mini"
   - For Sesame Distro Board V1: Select "ESP32 Dev Module"
   - For Sesame Distro Board V2 or V3: Select "ESP32S3 Dev Module"
4. **Configure board settings**:

   - **For Lolin S2 Mini**:
     - **Upload Speed**: 921600
     - **USB CDC On Boot**: "Enabled"
     - **Partition Scheme**: "Default 4MB with spiffs"
   - **For Distro Board V2 or V3 (ESP32-S3)**:
     - **USB CDC On Boot**: "Enabled" (Required for Serial Monitor)
     - **Flash Mode**: "QIO 80MHz"
     - **Partition Scheme**: "Default 4MB with spiffs"
5. **Select the correct port**:

   - Go to **Tools → Port** and select your ESP32's COM port
6. **Choose your board** in [board-config.h](board-config.h): set the line for your board to `1` and the others to `0`
   (`BOARD_S2_MINI` is the default). The servo and screen pins follow automatically.
7. **(Optional) Configure network mode**:

   - If you want the robot to connect to your WiFi network (for API access and remote control), edit the network configuration section (around line 17-22):

   ```cpp
   #define NETWORK_SSID "YourNetworkName"  // Your WiFi network name
   #define NETWORK_PASS "YourPassword"     // Your WiFi password
   #define ENABLE_NETWORK_MODE true        // Set to true to enable
   ```

   - Leave `ENABLE_NETWORK_MODE false` to use Access Point mode only
8. **Upload the firmware**:

   - Click the **Upload** button (→) in Arduino IDE
   - Wait for compilation and upload to complete
9. **Test the connection**:

   - Open Serial Monitor (**Tools → Serial Monitor**, set baud rate to 115200)
   - Reset the board - you should see startup messages and network information
   - The serial monitor provides individual motor control for testing and troubleshooting
   - **If using AP mode only**: Connect to the "Sesame-Controller" WiFi network and navigate to any website. The password is unique to your robot: it scrolls across the robot's screen after 30 seconds, and is printed in the Serial Monitor (type `wifi` to show it again)
   - **If using network mode**: Look for the "Connected to network!" message in Serial Monitor, then access via `http://sesame-robot.local` or the displayed IP address

### Troubleshooting

- **Linux USB Permissions**: If your port isn't showing up or you get "Permission Denied", you likely need to add your user to the `dialout` group: `sudo usermod -a -G dialout $USER`. Log out and back in for changes to take effect.
- **Upload fails**: Try holding the BOOT button while uploading, or try a different USB cable. For S3-based boards, the "USB CDC On Boot" setting is critical for finding the port after a reset.
- **Port not found**: Install the appropriate USB drivers (CP210x for S2 Mini, CH340 for some ESP32 boards). Windows 10/11 usually includes these.
- **Robot not moving**: Check power supply and servo connections; increase `motorCurrentDelay` in web settings if brownouts occur
- **"Battery too low"**: battery monitoring is on (board-config.h) and the pack is below `BATTERY_CUTOFF_V`. Charge it; the robot only accepts rest/stand/stop until then
- **Can't connect to network**:
  - Verify `ENABLE_NETWORK_MODE` is set to `true` and SSID/password are correct
  - Check Serial Monitor for connection status - look for "Connected to network!" or error messages
  - Ensure your WiFi network is 2.4GHz (ESP32 does not support 5GHz)
  - Try increasing the connection timeout in the code (currently 10 seconds / 20 attempts)
- **mDNS hostname not resolving**:
  - On Windows, install [Bonjour Print Services](https://support.apple.com/kb/DL999)
  - On Linux, ensure `avahi-daemon` is installed and running
  - Try accessing via IP address instead (check Serial Monitor for the assigned IP)
  - Some routers block mDNS traffic - check router settings or use IP address
- **API commands not working**:
  - Ensure you're sending POST requests to `/api/command` (not GET)
  - Verify `Content-Type: application/json` header is set
  - Check Serial Monitor for error messages and parsed command output
  - Test with a simple cURL command first to verify connectivity

## Firmware Architecture

The firmware is split into several key files to keep the logic organized and assets easy to manage:

- **[sesame-firmware-main.ino](sesame-firmware-main.ino)**: The main entry point containing the `setup()`, `loop()`, core system logic, network configuration, and API endpoints.
- **[face-bitmaps.h](face-bitmaps.h)**: A dedicated header for OLED face macros and raw bitmap data. Now includes extensive conversational faces for voice assistant integration.
- **[board-config.h](board-config.h)**: Board selection (pins) and optional battery monitoring.
- **[motion.h](motion.h)**: The motion system: the non-blocking servo engine, the step sequencer, the steerable walking gait, direct joint control with safety limits, and the custom move format. Plain C++ with no Arduino dependencies.
- **[movement-sequences.h](movement-sequences.h)**: All built-in tricks, written as data (lists of steps).
- **[speaker.h](speaker.h)** / **[audio.h](audio.h)**: The optional speaker: plays sound streamed over Wi-Fi and saved clips in its own task, and beeps.
- **[sound-effects.h](sound-effects.h)**: The robot noises (chirps and beeps) and which one goes with each move.
- **[legacy-moves.h](legacy-moves.h)**: Where to paste moves written the old way (`setServoAngle()` + `delayWithFace()`, e.g. exported from Sesame Studio).
- **[sesame-json.h](sesame-json.h)**: Small JSON reader for the API (no extra library needed).
- **[captive-portal.h](captive-portal.h)**: Contains the HTML, CSS, and JS for the web-based remote control interface.
- **[tests/](tests/)**: PC-side checks: `tests/run-host-tests.sh` runs the motion unit tests and type-checks the sketch (needs only `g++`).

## Technical Implementation Overview

The firmware is built on the Arduino-ESP32 framework. Currently the firmware is running on a single-core event loop, and hardware-based PWM timers for precise motor control.

### PWM & Servo Kinematics

- **Timer Allocation**: The firmware uses `ESP32PWM::allocateTimer(n)` to reserve hardware timers 0-3. This prevents conflicts with other peripherals and ensuring high-resolution PWM signals (50Hz frequency). Due to the limited number of timers, you may experience network errors upon adding additional devices or calls to the firmware. For example, in a modded version of the robot, I tried adding two ESCs and their servo controll to the code, and the CPU ran out of internal timers and caused the captive portal to die. If you are experiencing network errors with your custom firmware, check the timer allocation.
- **Pulse Width Mapping**: Leg servos are mapped from degrees (0-180) to microseconds (732us to 2929us). This range is set to the maximum travel on most hobby servos with a 180 degree limit, but can be edited in the `servos[i].attach()` calls. If you are using motors with a larger range of motion, like 270 degree servos, you need to set the PWM mapping to a different length of microseconds. For 270 degree servos specifically I found (833us to 2167us) works.
- **Motion Engine**: Every move only sets *targets*; `MotionEngine::update()` (called from `loop()`) moves the servos. In the default "fast" mode servos jump to their target one at a time, `motorCurrentDelay` (default 20ms) apart, exactly like the original firmware, to prevent VCC rail collapse (brownout) from simultaneous inductive loads. In "medium"/"slow" mode (and for joint control) they glide at a set number of degrees per second.
- **Staggered Activation (original note)**: To prevent VCC rail collapse (brownout) caused by simultaneous inductive loads, the `setServoAngle` helper introduces a mandatory `motorCurrentDelay` (default 20ms) between sequential pulses. This delay should be tweaked to your power setup. If you have a strong dedicated power supply you can try setting it to zero. It can also be changed while running through the AP controller settings menu.

### Communication & Networking Stack

- **Dual-Mode WiFi**: The ESP32 can simultaneously operate in both Access Point mode (for direct connections) and Station mode (connected to an existing network) using `WiFi.mode(WIFI_AP_STA)`.
- **SoftAP & Captive Portal**: The ESP32 initializes an Access Point using `WiFi.softAP()`. A `DNSServer` listens on UDP Port 53, using a wildcard "*" redirect to map all DNS queries to the internal gateway (`192.168.4.1`).
- **mDNS Service Discovery**: The firmware broadcasts `sesame-robot.local` via Multicast DNS (mDNS) using the `ESPmDNS` library, allowing network discovery without hardcoded IP addresses.
- **RESTful API Surface**: The `WebServer` handles both legacy URL-parameter endpoints and modern JSON-based API:
  - `/cmd?go=[dir]`: Legacy movement control
  - `/cmd?pose=[name]`: Legacy pose triggers
  - `/api/status`: JSON status endpoint (GET)
  - `/api/command`: JSON command endpoint (POST) - supports face-only updates and combined face+movement commands
  - `/getSettings` / `/setSettings`: Parameter configuration
- **Face-Only Command Support**: The `/api/command` endpoint intelligently detects face-only requests (no `command` field) and updates the display without triggering movement animations.
- **Non-Blocking Control Flow (2.0)**: Moves are state machines advanced from `loop()`, so HTTP handlers only set the next command and answer immediately; nothing waits inside a request. *(Before 2.0:)* Instead of `delay()`, the firmware used a custom `pressingCheck(String cmd, int ms)` function. This function polls `server.handleClient()` and `dnsServer.processNextRequest()` during animation frames, allowing for real-time interruptibility (e.g., immediate stop on button release). This pressingCheck protocol can be used for motion commands like walking to play each motion only when the button is held.

### Display & Graphics Subsystem

- **I2C Bus Hardware**: Utilizes the ESP32's hardware I2C controller at 400kHz (Fast Mode) for minimal latency when pushing full-frame buffers to the SSD1306 display.
- **Memory Management (`PROGMEM`)**: Large 128x64 bitmap arrays (1024 bytes per frame) are stored in Flash memory using the `PROGMEM` attribute.
- **Macro-Based Asset Management**: The firmware uses a `FACE_LIST` macro in [face-bitmaps.h](face-bitmaps.h) to automatically register and handle new faces, reducing the boilerplate required when adding animations.
- **Rendering Pipeline**: The `updateAnimatedFace()` function manages frame rates and sequence looping outside of the main movement logic to ensure smooth visual feedback even during complex movements.
- **Dynamic WiFi Info Overlay**: The `updateWifiInfoScroll()` function composites scrolling connection information over the face bitmap during the first 30 seconds of operation (before first input), drawing the face as background with a black bar and white text overlay for readability.
- **Idle Animation System**: Implements realistic idle behavior with randomized blinking (including double-blinks) and boomerang face animations, triggered automatically when no input is detected.

## Prerequisites & Development Environment

- **Board Support**: ESP32 by Espressif Systems (v2.0.0+ recommended). Lolin S2 Mini and ESP32-WROOM32 DevKitC are best supported.
- **Libraries**:
  - `ESP32Servo` **v3.0.9**: Low-level PWM timer management. (Pinned due to known multi-servo command leak in newer versions: [madhephaestus/ESP32Servo#103](https://github.com/madhephaestus/ESP32Servo/issues/103))
  - `Adafruit_SSD1306` & `Adafruit_GFX`: Buffer-based OLED rendering.
  - `ESPmDNS`: mDNS service discovery (included with ESP32 board support).
  - `DNSServer`: Captive portal DNS redirection (included with ESP32 board support).
  - `WebServer`: HTTP server implementation (included with ESP32 board support).
- **Tooling**: Arduino IDE 2.0+ recommended.

## Network Configuration & Connectivity

The firmware now supports **dual-mode WiFi operation**, allowing the robot to simultaneously act as an Access Point (for direct connections) and connect to your existing WiFi network (for integration with other devices and remote control).

### Access Point Mode (Default)

By default, the robot creates its own WiFi network:

- **SSID**: `Sesame-Controller`
- **Password**: unique to each robot: created at first boot, saved, shown on the robot's screen (scrolling text) and in the Serial Monitor (`wifi` command). To choose your own, set `AP_PASS` (8+ characters) in the sketch.
- **IP Address**: `192.168.4.1`

Connect to this network and navigate to any website to access the captive portal control interface. If you're having trouble connecting, try changing the password to something custom in the code's `#define AP_PASS` section.

### Set WiFi from the Web Interface (no re-flash)

You can join the robot to your network at runtime, without editing the code:

1. Connect to the `Sesame-Controller` access point and open the captive portal.
2. Go to **Settings → WiFi / Network**, tap **Scan for Networks**, and pick your **2.4GHz** network (or tick *Enter name manually* for a hidden SSID).
3. Enter the password and tap **Connect**. The connection runs in the background and the page polls for the result (takes ~15s). Your phone may briefly drop off the robot's network while the robot switches WiFi channel — it reconnects automatically and the page recovers.
4. On success the panel shows the link to `http://sesame-robot.local` and the assigned IP.

> Tick **Remember this network** to have the robot rejoin it after a power-off (saved on the robot; **Forget Saved Network** erases it). Without the tick, credentials are **not persisted** (the firmware sets `WiFi.persistent(false)`, so they are not written to flash) — after a reboot the robot returns to access-point mode and you re-enter them. (The compile-time method below survives reboots.)

### Network Mode (Optional)

To connect the robot to your home or office WiFi network:

1. **Enable Network Mode** in [sesame-firmware-main.ino](sesame-firmware-main.ino):

   ```cpp
   #define NETWORK_SSID "YourNetworkName"  // Your WiFi network name
   #define NETWORK_PASS "YourPassword"     // Your WiFi password
   #define ENABLE_NETWORK_MODE true        // Set to true to enable
   ```
2. **Flash the updated firmware** to your robot.
3. **Access via multiple methods**:

   - **mDNS Hostname**: `http://sesame-robot.local` (works on most devices)
   - **Network IP**: Check Serial Monitor at 115200 baud for the assigned IP address
   - **Still accessible via AP**: The robot maintains its Access Point even when connected to your network

### mDNS Discovery

The firmware includes an mDNS responder that broadcasts the hostname `sesame-robot.local` on your local network. This allows you to access the robot without knowing its IP address:

```bash
# Access from browser
http://sesame-robot.local

# Ping test
ping sesame-robot.local
```

**Note**: mDNS works natively on:

- macOS and iOS devices
- Linux with Avahi installed
- Windows 10+ (may require Bonjour service)

### Security Considerations

The firmware is designed for local network use and does not include authentication by default. When enabling network mode:

- **Local Network Only**: The robot responds to requests from any device on your network. Do not expose it to the internet without proper security measures.
- **No HTTPS**: Communication is unencrypted HTTP. Avoid transmitting sensitive data through the robot's API.
- **Access Point Password**: Each robot gets its own random password (no more shared `12345678`). It doubles as the password for firmware updates over Wi-Fi.
- **Trusted Networks**: Only connect your robot to trusted WiFi networks.

For enhanced security:

1. Keep the per-robot password, or set your own strong `AP_PASS`
2. Use network segmentation (IoT VLAN) to isolate the robot from critical devices
3. Implement firewall rules to restrict access to specific IP addresses
4. Consider adding authentication headers in a custom firmware fork for production deployments

### WiFi Information Display

The robot's OLED screen now features an intelligent WiFi info system:

- **First 30 seconds**: If no input is received, WiFi connection information scrolls across the top of the display
- **After first input**: WiFi info disappears to show only faces
- **Dual-mode info**: When connected to both AP and network, displays both connection details

The scrolling text includes:

- Access Point SSID and IP
- Network name and IP (if connected)
- mDNS hostname
- Captive portal instructions

## API Reference

The firmware exposes both legacy web endpoints and a modern JSON-based API for programmatic control.

### Legacy Web Endpoints

These endpoints use URL parameters and are primarily used by the web interface:

#### Movement Control

```http
GET /cmd?go=forward
GET /cmd?go=backward
GET /cmd?go=left
GET /cmd?go=right
GET /cmd?stop
```

#### Pose Control

```http
GET /cmd?pose=wave
GET /cmd?pose=dance
GET /cmd?pose=rest
GET /cmd?pose=stand
# ... (see movement-sequences.h for all available poses)
```

#### Individual Motor Control

```http
GET /cmd?motor=1&value=90
# motor: 1-8 (motor number)
# value: 0-180 (angle in degrees)
```

#### Settings Management

```http
GET /getSettings
# Returns: {"frameDelay":100,"motorCurrentDelay":20,"motorSpeed":"fast","faceFps":8,
#           "relaxAtRest":true,"volume":60,"speaker":false,"moveSounds":true,"subtrim":[0,0,0,0,0,0,0,0]}

GET /setSettings?frameDelay=120&motorCurrentDelay=25&motorSpeed=medium&faceFps=10&trim3=-4
# Values are clamped to safe ranges (frameDelay 20-1000, motorCurrentDelay 0-200,
# faceFps 1-30, trimN -90..90, volume 0-100, moveSounds 0/1), saved on the robot, and the applied settings returned.
```

`motorSpeed` is the trick speed: `fast` (original), `medium` or `slow` (smoother). Walking always uses the original timing.

### JSON API (Recommended for Network Clients)

The JSON API is designed for programmatic control from external devices, Python scripts, and IoT integrations.

#### Get Robot Status

```http
GET /api/status
```

**Response:**

```json
{
  "currentCommand": "forward",
  "busy": true,
  "currentFace": "walk",
  "firmware": "2.2",
  "networkConnected": true,
  "apIP": "192.168.4.1",
  "networkIP": "192.168.1.100",
  "battery": {"volts": 7.62, "low": false, "critical": false},
  "audio": {"speaker": true, "playing": false, "volume": 60, "port": 8081}
}
```

`audio.speaker` is false when no speaker is configured. `currentCommand` is what the robot is doing right now (`""` when idle), `busy` is true while anything moves. `battery` only appears when battery monitoring is enabled.

#### Send Commands

```http
POST /api/command
Content-Type: application/json

{
  "command": "forward",
  "face": "walk"
}
```

**Response:**

```json
{
  "status": "ok",
  "message": "Command executed"
}
```

#### Face-Only Updates

Send a face change without triggering movement:

```http
POST /api/command
Content-Type: application/json

{
  "face": "happy"
}
```

**Response:**

```json
{
  "status": "ok",
  "message": "Face updated"
}
```

A face sent on its own stays for 8 seconds, then the robot goes back to its previous face.

#### Stop Command

```http
POST /api/command
Content-Type: application/json

{
  "command": "stop"
}
```

Stop interrupts anything (walking, tricks, custom moves) and the robot stands up.

#### Errors

Unknown commands or faces get `400 {"error":"..."}` (they used to be accepted silently). When the battery is critically low, movement commands get `503`.

#### Walk with speed and turn

```http
POST /api/walk
Content-Type: application/json

{"speed": 0.6, "turn": 0.3, "ms": 3000}
```

- `speed`: -1 (backward) to 1 (forward); `turn`: -1 (right) to 1 (left). Both at full scale reproduce the classic forward/backward/left/right walks; anything in between gives curves and slower walking.
- `ms`: optional, 0-60000. The robot stops and stands by itself after this long, so a lost "stop" can't leave it walking forever. 0 or missing = until stopped.

#### Move joints directly

```http
POST /api/joints
Content-Type: application/json

{"R3": 120, "L3": 60, "speed": 300, "face": "happy"}
```

Sets any of the joints `R1 R2 L1 L2 R3 R4 L3 L4` (others stay put). `speed` is in degrees per second (default 300, 0 = instant). Angles are clamped to safe ranges so the legs can't collide (front hips: R1 80-180, L1 0-100; back hips: R2 0-100, L2 80-180; feet 0-180). Any other command or stop ends joint control.

#### Custom moves

```http
GET /api/moves
# {"walk":[...],"builtin":["rest","stand",...],"custom":["happy_hop"],
#  "descriptions":{"happy_hop":"a happy little hop"},"legacy":[],"saved":true}

POST /api/moves          (add or replace; saved on the robot - add ?save=0 to keep it until reboot only)
Content-Type: application/json

{
  "name": "happy_hop",
  "description": "a happy little hop",
  "face": "excited",
  "speed": 0,
  "end": "stand",
  "steps": [
    {"R3": 120, "L3": 60, "wait": 300},
    {"repeat": 3, "steps": [
      {"R4": 45, "L4": 135, "wait": 200},
      {"R4": 0, "L4": 180, "wait": 200}
    ]},
    {"face": "happy", "faceMode": "loop", "wait": 500}
  ]
}

POST /api/moves/delete
{"name": "happy_hop"}
```

Then play it like any trick: `{"command": "happy_hop"}`, `/cmd?pose=happy_hop`, or the **My Moves** buttons in the web page.

| Field | Meaning |
|---|---|
| `name` | 1-24 characters: lowercase letters, digits, `_`, `-`. Can't reuse a built-in name. |
| `description` | Optional, up to 120 characters. Sesame Brain reads it to know what the move does. |
| `face`, `faceMode` | Optional face at the start; mode `loop`, `once` or `boomerang` |
| `speed` | Optional, degrees/second (0 = as fast as possible, like the built-in tricks) |
| `end` | `stand` (default: stand up and idle) or `stay` |
| `steps` | Each step sets any joints, then waits `wait` ms (0-5000) after they arrive. A step can also change the `face`. `{"repeat": n, "steps": [...]}` repeats a block (n 1-20, nested up to 3 deep). |

Limits: 16 custom moves, 8 KB each, 2 minutes long at most; joint angles are clamped to the safe ranges above. Moves are stored in the robot's flash (LittleFS) and reloaded at boot.

#### Speaker

With a [speaker](#speaker-optional) wired in:

```http
POST /api/audio/tone
{"notes": [[880, 100], [0, 50], [440, 300, 1760]]}
    [Hz, ms] is a note, [0, ms] a pause, [Hz, ms, toHz] a slide; up to 32 notes

POST /api/audio/stop                               (also done by the "stop" command)
```

**Sounds kept on the robot** (firmware 2.2; they play with no PC, see [Sounds without the PC](#sounds-without-the-pc)):

```http
GET /api/sounds
# {"speaker":true,"moveSounds":true,"effects":["hello","happy",...],
#  "clips":[{"name":"wave","bytes":19870}],"maxClips":40,"maxClipBytes":524288,
#  "storage":{"used":612352,"total":1441792}}

POST /api/sound
{"name": "giggle"}          a saved clip with that name, or else the robot noise

POST /api/sounds/upload?name=wave
(a form upload of a 16-bit PCM WAV file, up to 512 KB; replaces a clip with the same name)

POST /api/sounds/delete
{"name": "wave"}

POST /api/command
{"command": "wave", "sound": true}     the move with its sound ("sound": "giggle" for another one)
```

```bash
curl -F "file=@hello.wav" "http://sesame-robot.local/api/sounds/upload?name=hello"
```

Clip names are 1-24 of `a-z 0-9 - _`. Errors: 400 (bad name or file, with the reason), 404 (no
such sound), 503 (no speaker), 507 (the robot's storage is full).

**Playing sound:** open a TCP connection to the robot on port 8081 and send a WAV file
(16-bit PCM, mono or stereo, 8000-48000 Hz). It plays while it arrives, so a long sound
needs no memory on the robot; a new sound interrupts the current one. From a PC:

```python
import socket
with socket.create_connection(("sesame-robot.local", 8081)) as s, open("hello.wav", "rb") as f:
    s.sendall(f.read())
```

`/api/status` shows `"playing": true` until it ends. (A plain TCP port is used rather than an
HTTP upload so the web server is never busy while the robot talks, and the robot can dance and
talk at the same time.)

### Available Commands

**Movement Commands:**

- `forward`, `backward`, `left`, `right` - Continuous movement (loops until stopped; see `/api/walk` for speed, turn and duration)
- `stop` - Immediately stop whatever is happening and stand

**Pose Commands (one-shot animations):**

- `rest`, `stand`, `wave`, `dance`, `swim`, `point`
- `pushup`, `bow`, `cute`, `freaky`, `worm`, `shake`
- `shrug`, `dead`, `crab`
- plus any custom move (`GET /api/moves`)

**Available Faces:**

- Movement faces: `walk`, `rest`, `stand`, `dance`, `wave`, etc.
- Conversational faces: `happy`, `sad`, `angry`, `surprised`, `sleepy`, `love`, `excited`, `confused`, `thinking`
- Talk variants: `talk_happy`, `talk_sad`, `talk_angry`, etc.
- Special: `idle`, `idle_blink`, `default`

### Python API Example

```python
import requests
import time

# Robot IP or hostname
robot_url = "http://sesame-robot.local"

# Get status
response = requests.get(f"{robot_url}/api/status")
status = response.json()
print(f"Current face: {status['currentFace']}")

# Make robot wave and show happy face
requests.post(f"{robot_url}/api/command", json={
    "command": "wave",
    "face": "happy"
})

time.sleep(3)

# Just change face without moving
requests.post(f"{robot_url}/api/command", json={
    "face": "excited"
})

# Stop movement
requests.post(f"{robot_url}/api/command", json={
    "command": "stop"
})
```

### cURL Examples

```bash
# Get robot status
curl http://sesame-robot.local/api/status

# Make robot dance
curl -X POST http://sesame-robot.local/api/command \
  -H "Content-Type: application/json" \
  -d '{"command":"dance","face":"dance"}'

# Change face only
curl -X POST http://sesame-robot.local/api/command \
  -H "Content-Type: application/json" \
  -d '{"face":"happy"}'

# Stop movement
curl -X POST http://sesame-robot.local/api/command \
  -H "Content-Type: application/json" \
  -d '{"command":"stop"}'
```

### Node.js/JavaScript Example

```javascript
const robotURL = 'http://sesame-robot.local';

// Get status
fetch(`${robotURL}/api/status`)
  .then(res => res.json())
  .then(data => console.log('Robot status:', data));

// Send command
fetch(`${robotURL}/api/command`, {
  method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({
    command: 'wave',
    face: 'happy'
  })
})
.then(res => res.json())
.then(data => console.log('Response:', data));

// Face-only update
fetch(`${robotURL}/api/command`, {
  method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({face: 'surprised'})
})
.then(res => res.json())
.then(data => console.log('Response:', data));
```

## Advanced Integration Examples

### Voice Assistant Integration

The combination of conversational faces, the JSON API, and network mode makes the Sesame Robot perfect for voice assistant projects. Here's an example using Python with speech recognition:

```python
import requests
import speech_recognition as sr
from textblob import TextBlob
import time

robot_url = "http://sesame-robot.local"

def analyze_sentiment(text):
    """Analyze sentiment and return appropriate face"""
    blob = TextBlob(text)
    polarity = blob.sentiment.polarity
  
    if polarity > 0.5:
        return "excited"
    elif polarity > 0.2:
        return "happy"
    elif polarity < -0.5:
        return "angry"
    elif polarity < -0.2:
        return "sad"
    else:
        return "thinking"

def set_robot_face(face, talking=False):
    """Update robot's face expression"""
    if talking:
        face = f"talk_{face}"
  
    requests.post(f"{robot_url}/api/command", json={"face": face})

# Initialize speech recognition
recognizer = sr.Recognizer()

while True:
    with sr.Microphone() as source:
        print("Listening...")
        set_robot_face("idle")
    
        try:
            audio = recognizer.listen(source, timeout=5)
            set_robot_face("thinking")
        
            text = recognizer.recognize_google(audio)
            print(f"You said: {text}")
        
            # Determine emotion and show talking face
            emotion = analyze_sentiment(text)
            set_robot_face(emotion, talking=True)
        
            # Process command...
            time.sleep(2)
        
            # Return to neutral
            set_robot_face(emotion, talking=False)
        
        except sr.WaitTimeoutError:
            set_robot_face("sleepy")
        except sr.UnknownValueError:
            set_robot_face("confused")
```

### Home Automation Integration

Integrate with Home Assistant or other home automation platforms:

```python
# Home Assistant automation example
import requests

def robot_notification(message_type):
    """Display robot emotion based on notification type"""
    robot_url = "http://sesame-robot.local"
  
    emotion_map = {
        "doorbell": "surprised",
        "alarm": "angry",
        "reminder": "thinking",
        "success": "happy",
        "error": "sad"
    }
  
    face = emotion_map.get(message_type, "default")
    requests.post(f"{robot_url}/api/command", json={"face": face})
  
    # Optional: add movement
    if message_type == "doorbell":
        requests.post(f"{robot_url}/api/command", json={
            "command": "wave",
            "face": "happy"
        })
```

### WebSocket Streaming (Advanced)

For real-time control with minimal latency, you can poll the status endpoint or implement a simple state machine:

```javascript
// React/Vue.js real-time robot control
class RobotController {
  constructor(robotURL) {
    this.url = robotURL;
    this.currentFace = 'default';
  }
  
  async updateEmotion(emotion, isSpeaking) {
    const face = isSpeaking ? `talk_${emotion}` : emotion;
  
    if (face !== this.currentFace) {
      await fetch(`${this.url}/api/command`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({face})
      });
  
      this.currentFace = face;
    }
  }
  
  async getStatus() {
    const res = await fetch(`${this.url}/api/status`);
    return await res.json();
  }
  
  async performAction(action, emotion = null) {
    const payload = {command: action};
    if (emotion) payload.face = emotion;
  
    await fetch(`${this.url}/api/command`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
  }
}

// Usage
const robot = new RobotController('http://sesame-robot.local');

// Set emotion without moving
await robot.updateEmotion('happy', false);

// Set talking face
await robot.updateEmotion('excited', true);

// Perform action with face
await robot.performAction('dance', 'excited');

// Check status
const status = await robot.getStatus();
console.log(`Robot is ${status.currentFace} and doing ${status.currentCommand}`);
```

## Firmware Updates over Wi-Fi (OTA)

Once the robot has been flashed by USB with firmware 2.0, later updates can go over Wi-Fi:

1. Have your PC on the same network as the robot (home Wi-Fi, or joined to `Sesame-Controller`).
2. In Arduino IDE, **Tools → Port** lists a network port named `sesame-robot` (or your hostname). Select it and click Upload.
3. When asked for a password, enter the robot's Wi-Fi password (screen or `wifi` serial command).

The robot stops moving and shows "Updating..." during the upload. Set `ENABLE_OTA false` in the sketch to disable it.

## Battery Monitoring (Optional)

With a voltage divider (100k from battery + to the pin, 33k from the pin to GND) on a free ADC pin, set `BATTERY_ADC_PIN` in [board-config.h](board-config.h). The robot then:
- reports `battery` in `/api/status` and on the web page,
- flags `low` below `BATTERY_LOW_V` (6.8 V for a 2S pack); the web page shows a warning,
- below `BATTERY_CUTOFF_V` (6.4 V) lies down (rest) and refuses movement commands except rest/stand/stop until charged (protects the cells).

Readings are averaged, and a level only counts after several readings in a row, so servo current spikes don't trigger it. Check the reading with the `batt` serial command and adjust `BATTERY_DIVIDER` if it differs from a multimeter.

## Speaker (Optional)

Give Sesame a voice of its own: Sesame Brain then talks, sings and plays its jokes' drum
roll from the robot itself instead of the PC. Without a speaker everything works as before.

**Parts** (prices in France, roughly):

| Part | Notes | Price |
|---|---|---|
| MAX98357A I2S amplifier board | Adafruit #3006 at Kubii / Gotronic, or the same chip as a clone on Amazon.fr / AliExpress | 3-8 € |
| Small speaker, 8 Ω, 1-3 W, 28-40 mm | 8 Ω draws less current than 4 Ω: kinder to the battery | 2-6 € |
| 470 µF capacitor, 10 V or more (optional) | Across the amplifier's VIN and GND, keeps servo noise out of the sound | < 1 € |

**Wiring** (S2 Mini; on other boards use any free GPIO):

| Amplifier pin | Connect to |
|---|---|
| VIN | 5V rail |
| GND | ground rail |
| BCLK | GPIO 7 |
| LRC | GPIO 9 |
| DIN | GPIO 11 |
| GAIN | not connected (9 dB) |
| SD | not connected (amplifier always on), or a free GPIO set as `SPEAKER_SD_PIN` to switch it off when quiet |
| + / - | the speaker |

Then in [board-config.h](board-config.h) set `SPEAKER_BCLK_PIN 7`, `SPEAKER_LRC_PIN 9`,
`SPEAKER_DIN_PIN 11`, and flash. The robot chirps when it starts. Adjust the volume in the web
page settings (with a **Test speaker** button), with Sesame Brain's `/volume 50`, or `vol 50`
in the Serial Monitor.

**Fitting it:** a 28 mm speaker is small enough to tuck into the body next to the electronics;
fix it with a drop of hot glue or double-sided foam tape, facing a gap in the shell so the
sound gets out (or drill a few 2 mm holes in the top cover above it). Check the space in your
print before ordering a bigger one. Keep the speaker's wires away from the servo wires.

**Power:** at full volume the amplifier can draw half an amp on top of the servos. If the robot
resets while talking and moving, lower the volume (60 is the default) or use an 8 Ω speaker.

### Sounds without the PC

Sesame Brain's voice needs the PC (the AI model and the voice run there). Without it, the robot
still has sounds of its own:

- **Robot noises:** chirps and beeps made on the robot (hello, happy, excited, giggle, love,
  tada, yes, no, question, surprised, uhoh, sad, sleepy, boing, robot, beep). Each trick started
  from the **web page** or the Serial Monitor plays its noise: wave says hello, dance gets
  excited, dead is sad... (walking doesn't beep). Moves sent by Sesame Brain stay quiet, since
  it does its own talking. Turn this off with **Sounds with moves** in the web page settings.
  The **Sounds** panel on the web page has a button for each noise.
- **Saved voice clips:** short WAV files kept in the robot's flash. A clip named after a move
  (`wave`, `dance`, `bow`...) is said instead of the noise when the robot does that move from
  the web page; `boot` is said at start-up, `lowbattery` when the battery gets low. Other clips
  (jokes, "good night"...) get a button in the **Sounds** panel.
  - Easiest: Sesame Brain records a starter set with the Windows voice and saves it on the
    robot: `python -m sesame_brain --install-clips`, or `/clips install` while chatting.
    `/clip wave Hello Emma!` records your own.
  - Or upload any WAV in the web page settings (**Save a voice clip**), or with `curl` (above).
    16-bit PCM, mono, 11025 or 16000 Hz is best: about 22-32 KB per second.

**Room:** with the "Default 4MB with spiffs" partition scheme the robot has about 1.4 MB of file
space, shared with learned moves: roughly a minute of voice at 11 kHz. The web page settings
show what is left. At most 40 clips, 512 KB each.

## Eyes and Ears (Optional)

A camera and microphone for the robot, so Sesame Brain's PC can be in another room: a XIAO
ESP32S3 Sense in a small printed pod on top of the robot, just behind the cat ears
([the pod and its cat top cover](../hardware/printing/sesame-head/README.md)), powered from the
5 V rail, with its own small firmware in [sesame-head/](sesame-head/README.md). It talks to the PC over Wi-Fi, so nothing changes in
this firmware.

## Serial Console

Open the Serial Monitor at 115200 baud and type `help`:

| Command | Action |
|---|---|
| `rn wf` / `rn wb` / `rn tl` / `rn tr` | walk forward/back, turn left/right |
| `stop` | stop and stand |
| `run <move>` | any built-in or custom move, e.g. `run dance` |
| `rn rs`, `rn st`, `rn wv`, `rn dn`, ... | short names for the tricks |
| `face <name>` | show a face |
| `<motor 0-7> <angle>` / `all <angle>` | move servos directly (no limits; for assembly) |
| `st` / `st <motor> <-90..90>` / `st save` / `st reset` | servo calibration (subtrim) |
| `batt` | battery voltage |
| `beep` / `vol <0-100>` | test the speaker / set and save its volume |
| `sounds` / `sound <name>` | list / play the robot noises and saved clips |
| `wifi` | Wi-Fi name, password and addresses |

## Writing Moves in Code

Three ways, from easiest:
1. **JSON over the API** (`POST /api/moves`), see [Custom moves](#custom-moves). No reflash, saved on the robot.
2. **Step tables** in [movement-sequences.h](movement-sequences.h): copy a trick, change the angles, add it to `BUILTIN_MOVES`.
3. **Old-style code** (`setServoAngle()` + `delayWithFace()`, e.g. from Sesame Studio): paste the function into [legacy-moves.h](legacy-moves.h) and add it to `LEGACY_MOVES`. It still works, and Stop still interrupts it.

## Checking Changes on a PC

```bash
firmware/tests/run-host-tests.sh
```

Runs the motion unit tests (gait matches the original walking code, tricks finish, Stop interrupts, custom move parsing, safety limits) and type-checks the whole sketch against stand-in Arduino headers. Needs only `g++`; no ESP32 toolchain or robot.

## Idle Animation System

The firmware includes an intelligent idle animation system that activates automatically:

### Behavior

- **Activation**: When the robot has received no commands for a period, it enters idle mode
- **Idle Face**: Displays a gentle "breathing" animation using the `idle` face in `FACE_ANIM_BOOMERANG` mode
- **Blinking**: Randomly triggers blink animations (3-7 second intervals)
- **Double Blinks**: 30% chance of a double blink for realistic behavior
- **Exit**: Any movement command or input immediately exits idle mode

### Technical Implementation

The idle system uses:

- `enterIdle()` - Activates idle face with boomerang animation
- `exitIdle()` - Returns to normal operation
- `updateIdleBlink()` - Manages random blink timing and double-blink logic
- `scheduleNextIdleBlink()` - Randomizes blink intervals for natural appearance

To customize idle behavior, modify the timing values in [sesame-firmware-main.ino](sesame-firmware-main.ino):

```cpp
scheduleNextIdleBlink(3000, 7000);  // Min and max ms between blinks
```

## Asset Pipeline & Face Customization

The firmware includes an intelligent idle animation system that activates automatically:

### Behavior

- **Activation**: When the robot has received no commands for a period, it enters idle mode
- **Idle Face**: Displays a gentle "breathing" animation using the `idle` face in `FACE_ANIM_BOOMERANG` mode
- **Blinking**: Randomly triggers blink animations (3-7 second intervals)
- **Double Blinks**: 30% chance of a double blink for realistic behavior
- **Exit**: Any movement command or input immediately exits idle mode

### Technical Implementation

The idle system uses:

- `enterIdle()` - Activates idle face with boomerang animation
- `exitIdle()` - Returns to normal operation
- `updateIdleBlink()` - Manages random blink timing and double-blink logic
- `scheduleNextIdleBlink()` - Randomizes blink intervals for natural appearance

To customize idle behavior, modify the timing values in [sesame-firmware-main.ino](sesame-firmware-main.ino):

```cpp
scheduleNextIdleBlink(3000, 7000);  // Min and max ms between blinks
```

## Hardware Abstraction Layer (HAL)

The firmware abstracts pin definitions in [board-config.h](board-config.h) (`SERVO_PINS` array, `I2C_SDA`/`I2C_SCL`). The default configuration is optimized for the **Sesame Distro Board V1, V2, or V3** and **Lolin S2 Mini**, but is easily portable to any ESP32 with WiFi capability (e.g., S3, C3, or DevKit V1).

### Pin Configuration Tables

#### Lolin S2 Mini (ESP32-S2)

| Motor/Component   | Array Index | GPIO Pin     | Notes                        |
| ----------------- | ----------- | ------------ | ---------------------------- |
| Motor 0           | 0           | 1            | R1                           |
| Motor 1           | 1           | 2            | R2                           |
| Motor 2           | 2           | 4            | L1                           |
| Motor 3           | 3           | 6            | L2                           |
| Motor 4           | 4           | 8            | R4                           |
| Motor 5           | 5           | 10           | R3                           |
| Motor 6           | 6           | 13           | L3                           |
| Motor 7           | 7           | 14           | L4                           |
| **I2C SDA** | -           | **33** | SSD1306 Data (Hardware I2C)  |
| **I2C SCL** | -           | **35** | SSD1306 Clock (Hardware I2C) |

#### Sesame Distro Board V1 (ESP32-WROOM32)

| Motor/Component   | Array Index | GPIO Pin     | Notes                        |
| ----------------- | ----------- | ------------ | ---------------------------- |
| Motor 0           | 0           | 15           | R1                           |
| Motor 1           | 1           | 2            | R2                           |
| Motor 2           | 2           | 23           | L1                           |
| Motor 3           | 3           | 19           | L2                           |
| Motor 4           | 4           | 4            | R4                           |
| Motor 5           | 5           | 16           | R3                           |
| Motor 6           | 6           | 17           | L3                           |
| Motor 7           | 7           | 18           | L4                           |
| **I2C SDA** | -           | **21** | SSD1306 Data (Hardware I2C)  |
| **I2C SCL** | -           | **22** | SSD1306 Clock (Hardware I2C) |

#### Sesame Distro Board V3 (ESP32-S3)

| Motor/Component   | Array Index | GPIO Pin    | Notes                        |
| ----------------- | ----------- | ----------- | ---------------------------- |
| Motor 0           | 0           | 4           | R1                           |
| Motor 1           | 1           | 5           | R2                           |
| Motor 2           | 2           | 6           | L1                           |
| Motor 3           | 3           | 7           | L2                           |
| Motor 4           | 4           | 10          | R4                           |
| Motor 5           | 5           | 11          | R3                           |
| Motor 6           | 6           | 12          | L3                           |
| Motor 7           | 7           | 13          | L4                           |
| **I2C SDA** | -           | **8** | SSD1306 Data (Hardware I2C)  |
| **I2C SCL** | -           | **9** | SSD1306 Clock (Hardware I2C) |

#### Sesame Distro Board V2 (ESP32-S3)

| Motor/Component   | Array Index | GPIO Pin    | Notes                        |
| ----------------- | ----------- | ----------- | ---------------------------- |
| Motor 0           | 0           | 4           | R1                           |
| Motor 1           | 1           | 5           | R2                           |
| Motor 2           | 2           | 6           | L1                           |
| Motor 3           | 3           | 7           | L2                           |
| Motor 4           | 4           | 15          | R4                           |
| Motor 5           | 5           | 16          | R3                           |
| Motor 6           | 6           | 17          | L3                           |
| Motor 7           | 7           | 18          | L4                           |
| **I2C SDA** | -           | **8** | SSD1306 Data (Hardware I2C)  |
| **I2C SCL** | -           | **9** | SSD1306 Clock (Hardware I2C) |

### Porting to Other ESP32 Variants

To port this to a different ESP32 variant, add a board block with its `SERVO_PINS` and `I2C_` defines in [board-config.h](board-config.h). Ensure the chosen pins are PWM-capable and not "input-only".

## Asset Pipeline & Face Customization

To maintain a clean main source file and optimize performance, face bitmaps are decoupled from the primary logic. Faces are managed in [face-bitmaps.h](face-bitmaps.h) using a "Single Source of Truth" macro system.

### Face Library

The firmware includes an extensive library of faces organized into three categories:

#### Movement Faces

Synchronized with physical poses and animations:

- `walk`, `rest`, `stand`, `swim`, `dance`, `wave`, `point`
- `pushup`, `bow`, `cute`, `freaky`, `worm`, `shake`, `shrug`
- `dead`, `crab`, `idle`, `idle_blink`

#### Conversational Faces

Designed for expressive communication and voice assistant integration:

- **Base emotions**: `happy`, `sad`, `angry`, `surprised`, `sleepy`, `love`, `excited`, `confused`, `thinking`
- **Talk variants**: `talk_happy`, `talk_sad`, `talk_angry`, `talk_surprised`, `talk_sleepy`, `talk_love`, `talk_excited`, `talk_confused`, `talk_thinking`

The "talk_" variants feature open mouths for lip-sync and animated speech. These faces are perfect for:

- Voice assistant projects (Alexa, Google Assistant, custom TTS)
- Chatbot interfaces controlled via the JSON API
- Interactive storytelling and educational applications
- Remote-controlled performances

#### Special Faces

- `default` - The startup/fallback face
- `idle` - Gentle breathing animation for idle state
- `idle_blink` - Blink animation triggered randomly during idle

### Adding Custom Faces

### Workflow:

1. **Image Creation**: Find faces using Kaomoji or [Emojicombos](https://emojicombos.com/kaomoji). Create a `128x64` image in a tool like [jsPaint](https://jspaint.app/).
2. **Bitmap Conversion**: Use [image2cpp](https://javl.github.io/image2cpp/) with `Horizontal` scaling, `128x64` resolution, and `Arduino Code` output.
3. **Registration**:
   - Add your face name to the `FACE_LIST` macro in [face-bitmaps.h](face-bitmaps.h).
   - Paste the generated C array into [face-bitmaps.h](face-bitmaps.h) right after the last bitmap in the list.
   - (Optional) For animations, add numbered suffixes (e.g., `_1`, `_2`) and register the FPS in the `faceFpsEntries` in [sesame-firmware-main.ino](sesame-firmware-main.ino).

### Animating Faces

For an animation to be recognized by the `MAKE_FACE_FRAMES` macro, your array names in [face-bitmaps.h](face-bitmaps.h) must follow a strict naming convention:

- **Root Frame**: `epd_bitmap_myface` (This is required and acts as frame 0).
- **Subsequent Frames**: `epd_bitmap_myface_1`, `epd_bitmap_myface_2`, etc.
- **Limit**: The default system supports up to 6 frames per face (Root + 5 numbered frames).
- **Animation Modes**: Animations can be configured to play as a `LOOP` (restarts at frame 0), `ONCE` (stops on the final frame), or `BOOMERANG` (plays forward then reverses). These modes are typically defined in [movement-sequences.h](movement-sequences.h) when triggerring a pose.

### Macro System

The `FACE_LIST` macro uses X-Macros to automatically generate variable declarations and registration objects:

```cpp
#define FACE_LIST \
    X(walk) \
    X(rest) \
    X(my_new_face) // Just add this line!
```

This eliminates the need to manually update multiple switch statements or arrays when adding new assets.

## Execution & Deployment

1. **Toolchain**: Configure your IDE for `ESP32 Dev Module` or `Lolin S2 Mini`.
2. **Calibration**: Use the Serial Monitor (115200) to send manual step commands (e.g., `rn wf`).
3. **Power Management**: If the robot brownouts during movement, increase `motorCurrentDelay` in the web settings to further stagger servo bursts.
