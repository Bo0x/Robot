# Sesame Head: the Robot's Eyes and Ears

A tiny board on the front of the robot with a **camera** and a **microphone**, so the kids talk
to Sesame and play copy-me *where the robot is*, while the PC running Sesame Brain stays in
another room. It sends the sound and pictures to the PC over the home Wi-Fi; the PC does the
listening (Whisper) and the pose tracking, and the robot answers from its own speaker.

```
 Playroom                                               Desk room
 ┌──────────────── robot ─────────────────┐            ┌────────── PC ───────────┐
 │ head (XIAO ESP32S3 Sense) ─ mic, camera ├── Wi-Fi ──►│ Sesame Brain: Whisper,  │
 │ S2 Mini ─ motors, face, speaker         │◄── Wi-Fi ──┤ the AI model, copy-me   │
 └─────────────────────────────────────────┘            └─────────────────────────┘
```

The head is a separate board with its own firmware. The robot's main board doesn't change.
Only two wires connect them: 5 V and ground.

## Parts

| Part | Where | Price (France) |
|---|---|---|
| **Seeed Studio XIAO ESP32S3 Sense** (camera + microphone + Wi-Fi antenna included) | Kubii, Gotronic, Mouser, seeedstudio.com, AliExpress | 15-25 € |
| 2 wires (22-26 AWG) to the robot's 5 V and ground rails | the wire kit | |
| *Optional, for the smaller "eye" holder:* OV2640 camera with a ~75 mm cable (24 pins, 0.5 mm) | AliExpress | 3-6 € |

Make sure it is the **Sense** version (with the camera board), not the plain XIAO ESP32S3.

## Flash it

1. In Arduino IDE (set up as in [firmware/README.md](../README.md#how-to-flash-the-firmware)), the
   ESP32 board package must be version 2.0.8 or newer.
2. Open [sesame-head.ino](sesame-head.ino) directly (this folder already has the right name).
3. Edit [head-config.h](head-config.h): your home Wi-Fi name and password (2.4 GHz). The other
   settings can stay as they are for now.
4. **Tools**:
   - **Board:** XIAO_ESP32S3
   - **PSRAM:** OPI PSRAM (the camera needs it)
   - **Port:** the XIAO's COM port. If none appears: hold **B** (boot), plug in the USB-C
     cable, release **B**.
5. Upload. In the Serial Monitor (115200) it prints `Connected: http://sesame-head.local`.
6. Before mounting it, open **http://sesame-head.local** on a phone or the PC. Press **Show the
   camera**, and talk or clap to watch the **microphone level** move.
   (If `.local` names don't work on your PC, use the IP address from the Serial Monitor.)

Screw the little **Wi-Fi antenna** onto its U.FL connector: without it the Wi-Fi only reaches
a metre or two.

## Wire and mount it

- **Power:** the XIAO's **5V** pin to the robot's 5 V rail, **GND** to the ground rail. That's
  all; it talks to the PC by Wi-Fi, not to the robot's board.
- **Where:** just behind the cat ears, in a printed holder with a matching cat top cover
  ([both versions](../../hardware/printing/sesame-head/README.md)): the **pod**, half sunk into
  the cover, or the smaller **eye** with a long-cable camera and the board inside the body. The camera looks forward over the face, **tilted up 25°**:
  the robot is close to the floor, and pointing straight ahead it would see the kids' legs.
  Tilted up, it sees their arms from about 1.5-3 m away, which is what copy-me needs.
- **Antenna:** stuck inside the cover, on the ceiling behind the pod.
- **Microphone:** it stays in the pod, which is open at the front and has vents; don't cover
  them with glue.
- Picture sideways, upside down or mirrored? Set `CAMERA_ROTATE`, `CAMERA_VFLIP` or
  `CAMERA_HMIRROR` in head-config.h and flash again.

## Use it

Nothing to set on the PC: Sesame Brain looks for `sesame-head.local` when it starts, then
listens through the robot (hands-free turns on by itself: "Sesame, do a dance!"), and copy-me
uses the robot's camera. If Sesame Brain starts before the robot is switched on, it waits for
the robot (`SESAME_WAIT=1` in `start.bat`, the default) and reconnects whenever the robot is
switched off and on again.

- The orange LED on the XIAO is **on while it sends sound or pictures** to the PC.
- The camera only runs during copy-me (and turns itself off 15 s later: it gets warm).
- The microphone sends sound to the PC while Sesame Brain runs. The PC only *acts* on what
  comes after "Sesame" (or "stop"); nothing is recorded or leaves your home network.

## Hearing from across the room

The microphone is small. Kids get the best results within about 2 m of the robot, speaking
towards it. If Sesame misses what they say, raise `MIC_GAIN` in head-config.h (watch the level
meter: it should jump when someone talks and stay low otherwise). While the robot is walking,
the servo noise makes it harder to hear; "stop" still works best said loudly.

While the robot talks, Sesame Brain doesn't listen (so it doesn't answer itself).

## Privacy and security

Anyone on your home Wi-Fi can open the camera and microphone, like most baby monitors. To
prevent that, set a password in `HEAD_KEY` (letters and digits) and the same in
`SESAME_HEAD_KEY` in `start.bat`. The head never connects to the internet by itself.

## Power

The head uses about 0.1 A while listening and up to 0.3 A with the camera on, on top of the
servos. On battery, the robot runs a little less long. If the robot resets during copy-me,
see the power tips in [firmware/README.md](../README.md#speaker-optional).

## Troubleshooting

| Problem | Try |
|---|---|
| No `Connected` in the Serial Monitor | Wi-Fi name and password in head-config.h; the network must be 2.4 GHz; antenna fitted |
| "Camera failed to start" | Tools > PSRAM: OPI PSRAM; the camera ribbon pushed fully into its connector on the Sense board |
| Sesame Brain says it uses the PC's microphone | It didn't find the head: is it on the same Wi-Fi? Set its IP address in `start.bat`: `set SESAME_HEAD=192.168.1.43` |
| "wrong key (HEAD_KEY)" | `SESAME_HEAD_KEY` in start.bat must match `HEAD_KEY` |
| Sesame hears nothing / everything | `MIC_GAIN` up / down, check the level meter |
| Copy-me doesn't see the arms | Tilt the camera up more, stand 2-3 m away, good light |
