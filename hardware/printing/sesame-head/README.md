# Sesame Head Holders (Cat Top Cover)

Holders for the robot's eyes and ears (the **Seeed XIAO ESP32S3 Sense**, see
[firmware/sesame-head](../../../firmware/sesame-head/README.md)), just behind the cat ears, with
the camera looking forward over the face and tilted up 25° so it sees the kids' arms. Two
versions:

| | **Pod**: the camera that comes with the board | **Eye**: a camera on a long cable (smaller) |
|---|---|---|
| Looks | <img src="pod-preview-front.png" alt="Pod between the cat ears" width="100%"> | <img src="eye-preview-front.png" alt="Small eye between the cat ears" width="100%"> |
| Shows above the cover | 22 × 27 mm, 14 mm tall (as tall as the ears) | 16 × 10 mm, 11 mm tall (lower than the ears) |
| Extra part | none | an OV2640 camera with a ~75 mm cable (3-6 €), see below |
| The board | in the pod (half inside the body) | inside the body, under small holes for the microphone |
| Updating the head's firmware | USB-C plug reachable at the top of the pod | take the top cover off to plug in the USB-C cable |

## The Pod

### Files

| File | What | Print |
|---|---|---|
| [Sesame-Head-Pod.stl](Sesame-Head-Pod.stl) | The holder | Already lying on its side: **no supports**. PLA, 0.2 mm layers, 3 walls, 20 % infill, about 3 g |
| [Top-Cover-Cat-v100-Head.stl](Top-Cover-Cat-v100-Head.stl) | [Top-Cover-Cat-v100](../stl/top-covers/Top-Cover-Cat-v100.stl) with the slot for the pod cut out | **Print this instead of the normal cat cover**, with the same supports ([printing guide](../README.md)) |
| [sesame-head-pod.scad](sesame-head-pod.scad) | The design (OpenSCAD), to adjust it | |

Print the pod first and check the board fits before printing the cover (about 2 hours).

### Fitting

1. **Board into the pod:** the camera looks out of the big front window, the **USB-C plug at
   the top** (so you can still plug in a cable to update it). It slides in from the top. If it
   is loose, a piece of foam tape behind it holds it.
2. **Wires:** solder the two wires (22-26 AWG) to the XIAO's **5V** and **GND** pins, next to the
   USB-C plug. Run them down the back of the pod; the cover has a notch for them at the back of
   the slot.
3. **Antenna:** screw it on (U.FL connector), lead its cable down the back with the wires, and
   stick the flat antenna inside the cover, on the ceiling behind the pod. Plastic doesn't block
   Wi-Fi; metal and wires do, so keep it away from them.
4. **Pod into the cover:** push it into the slot from above until the small rims rest on the
   cover. A few dots of hot glue from inside the cover hold it. Then the wires go to the 5 V and
   ground rails like every other part.
5. Open **http://sesame-head.local**, press **Show the camera**, and turn the picture the right
   way up with `CAMERA_ROTATE`, `CAMERA_VFLIP` and `CAMERA_HMIRROR` in
   [head-config.h](../../../firmware/sesame-head/head-config.h). It depends on how the camera is
   fixed on your board.

### Sound

- **Microphone:** it's on the Sense board, which stays in the pod. The front window is open,
  the cover has a gap just in front of it, and the pod has vents at the sides and back, so
  sound gets in without opening up the body.
- **Speaker:** the pod takes the space under the top of the cover, so the speaker stays where
  the build guide puts it: inside beside the electronics, facing the gap at the side of the
  cover (the wire channel).

## The Eye

| Side | |
|---|---|
| <img src="eye-preview-side.png" alt="Small eye behind the ears, seen from the side" width="100%"> | Only the camera module shows, in a small eye. Its long cable goes down into the body to the board, which is stuck under a patch of small holes in the cover so its microphone hears. |

### The extra camera

An **OV2640 camera module with a 75 mm cable** (24 pins, 0.5 mm pitch, the kind sold for
ESP32-CAM boards), about 3-6 € on AliExpress. It replaces the short camera that comes with the
Sense board. The Sense board uses this kind of 24-pin camera connector, but I couldn't check a
particular long-cable module against it. Before buying, look for a listing or a review that says
it works with the **XIAO ESP32S3 Sense**. The cable's contacts must face the same way as the
original camera's.

### Files

| File | What | Print |
|---|---|---|
| [Sesame-Eye.stl](Sesame-Eye.stl) | The eye | Already lying on its side: **no supports**. 3 walls, about 1 g |
| [Top-Cover-Cat-v100-Eye.stl](Top-Cover-Cat-v100-Eye.stl) | The cat cover with the slot for the eye and the microphone holes | **Instead of the normal cat cover**, same supports |
| [sesame-eye.scad](sesame-eye.scad) | The design (OpenSCAD) | |

### Fitting

1. **Camera into the eye:** the camera slides up into the eye from below, lens forward, until
   the lens sits in the round hole. The cable hangs out of the bottom. A drop of glue holds it.
2. **Eye into the cover:** feed the cable down through the slot behind the ears, push the eye
   in until its rims rest on the cover, a few dots of hot glue from inside.
3. **The board** goes inside the cover, under the patch of small holes behind the eye. Find
   the **microphone** on the Sense board (a tiny metal rectangle with a pinhole). Put that side
   towards the holes, with two pads of thick (2-3 mm) double-sided foam tape at the two short
   ends, so there's an air gap and room for the camera plug. Don't put tape over the microphone.
4. **Cable:** plug the camera cable into the Sense board's camera connector, with the contacts
   the same way round as the original camera. Fold the spare cable gently: no sharp creases.
5. **Wires and antenna:** 5V and GND to the 5 V and ground rails. Stick the flat antenna
   inside the cover too, away from the wires.
6. Check the picture on **http://sesame-head.local** and turn it the right way up with
   `CAMERA_ROTATE`, `CAMERA_VFLIP` and `CAMERA_HMIRROR` in
   [head-config.h](../../../firmware/sesame-head/head-config.h). Flash the board **before**
   closing the cover: to update it later, take the top cover off.

The speaker stays inside beside the electronics, facing the gap at the side of the cover.

## Adjusting the designs

These parts haven't been printed and tried with a real board or camera yet. Measure yours
first:
- **The pod:** the numbers come from Seeed's published size (21 × 17.8 × 15 mm with the camera),
  and the camera lens is assumed to be in the middle of the board.
- **The eye:** the numbers come from a typical OV2640 module (8.5 mm square, 4 mm thick, 7.2 mm
  lens, 12.5 mm wide cable). Set yours in `cam_w`, `cam_t`, `lens_d` and `flex_w` at the top of
  `sesame-eye.scad`.

To change them, install [OpenSCAD](https://openscad.org) (free), open the `.scad` file, change
the numbers at the top, and export both STLs again (`F6`, then `File > Export`; set `part` to
`"pod"` or `"eye"`, then to `"cover"`). For the pod:

| Setting | Change it when |
|---|---|
| `lens_from_bottom` | The lens isn't in the middle of the board: measure from the end opposite the USB-C plug to the middle of the lens. The pod sinks in as far as it can while the camera stays above the cover |
| `stack`, `board_w`, `board_h` | The board doesn't fit or is loose |
| `fit` | Everything is a bit tight on your printer: 0.6 |
| `tilt` | The camera sees too much ceiling (lower it) or cuts off raised arms (raise it) |
| `front_x` | To move the pod forward or back on the cover |

It's made for the cat cover. The other covers have the same body, so it should also work with
them (change `cover_stl`), but OpenSCAD can't cut the Enclosed cover's file as it is.
