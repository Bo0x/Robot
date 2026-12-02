# Sesame Head Pod (Cat Top Cover)

A small holder for the robot's eyes and ears (the **Seeed XIAO ESP32S3 Sense**, see
[firmware/sesame-head](../../../firmware/sesame-head/README.md)). It sits half sunk into the top
cover just behind the cat ears, with the camera looking forward over the face and tilted up 25°
so it sees the kids' arms.

| Front | Side |
|---|---|
| <img src="preview-front.png" alt="Pod between the cat ears, seen from the front" width="100%"> | <img src="preview-side.png" alt="Pod behind the ears, seen from the side" width="100%"> |

About 14 mm shows above the cover, about as tall as the ears. The other 14 mm sits inside the
body, above the electronics.

## Files

| File | What | Print |
|---|---|---|
| [Sesame-Head-Pod.stl](Sesame-Head-Pod.stl) | The holder | Already lying on its side: **no supports**. PLA, 0.2 mm layers, 3 walls, 20 % infill, about 3 g |
| [Top-Cover-Cat-v100-Head.stl](Top-Cover-Cat-v100-Head.stl) | [Top-Cover-Cat-v100](../stl/top-covers/Top-Cover-Cat-v100.stl) with the slot for the pod cut out | **Print this instead of the normal cat cover**, with the same supports ([printing guide](../README.md)) |
| [sesame-head-pod.scad](sesame-head-pod.scad) | The design (OpenSCAD), to adjust it | |

Print the pod first and check the board fits before printing the cover (about 2 hours).

## Fitting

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

## Sound

- **Microphone:** it's on the Sense board, which stays in the pod. The front window is open,
  the cover has a gap just in front of it, and the pod has vents at the sides and back, so
  sound gets in without opening up the body.
- **Speaker:** the pod takes the space under the top of the cover, so the speaker stays where
  the build guide puts it: inside beside the electronics, facing the gap at the side of the
  cover (the wire channel).

## Adjusting the design

These parts haven't been printed and tried with a real board yet. Measure yours first: the
numbers come from Seeed's published size (21 × 17.8 × 15 mm with the camera). The camera lens is
assumed to be in the middle of the board.

To change them, install [OpenSCAD](https://openscad.org) (free), open `sesame-head-pod.scad`,
change the numbers at the top, and export both STLs again (`F6`, then `File > Export`; set
`part` to `"pod"`, then to `"cover"`):

| Setting | Change it when |
|---|---|
| `lens_from_bottom` | The lens isn't in the middle of the board: measure from the end opposite the USB-C plug to the middle of the lens. The pod sinks in as far as it can while the camera stays above the cover |
| `stack`, `board_w`, `board_h` | The board doesn't fit or is loose |
| `fit` | Everything is a bit tight on your printer: 0.6 |
| `tilt` | The camera sees too much ceiling (lower it) or cuts off raised arms (raise it) |
| `front_x` | To move the pod forward or back on the cover |

It's made for the cat cover. The other covers have the same body, so it should also work with
them (change `cover_stl`), but OpenSCAD can't cut the Enclosed cover's file as it is.
