// Sesame Head pod: holds the XIAO ESP32S3 Sense (camera + microphone) half
// sunk into the robot's top cover, just behind the cat ears, camera tilted up.
// Also makes the matching top cover, with the slot for the pod cut out.
// Made for Top-Cover-Cat-v100.
//
// Export each part (OpenSCAD 2021 or newer):
//   openscad -D 'part="pod"'      -o Sesame-Head-Pod.stl          sesame-head-pod.scad
//   openscad -D 'part="cover"'    -o Top-Cover-Cat-v100-Head.stl  sesame-head-pod.scad
//   openscad -D 'part="assembly"' -o preview.png                  sesame-head-pod.scad
//
// Robot coordinates (the original STLs, turned so Z is up here):
//   -X = the front (the face screen, under the cat ears), +X = the back (power
//   switch). The flat top of the cover is at Z = 55.62, its centre line at Y = -2.35.

part = "assembly";  // "pod", "cover" or "assembly"

// --- The board (XIAO ESP32S3 Sense + expansion board + camera) ---
board_w = 17.8;     // across
board_h = 21.0;     // tall (USB-C end at the top)
stack   = 15.0;     // thickness: XIAO + expansion board + camera module
fit     = 0.4;      // clearance around the board; 0.6 if your printer prints tight
// Measure on your board: from the bottom edge (the end opposite the USB-C
// plug) to the middle of the camera lens. The pod sinks into the body as far as
// it can while the whole camera stays above the cover.
lens_from_bottom = 10.5;
cam_size = 8.5;     // the camera module (square)

// --- The pod ---
tilt    = 25;       // camera tilted up (degrees), so it sees the kids' arms
wall    = 1.6;
lip     = 1.6;      // the frame in front of the board, at the sides and bottom
floor_t = 1.6;
cam_clear = 1.0;    // camera's lower edge above the cover
collar  = 2.5;      // rests on the cover in front of and behind the slot
collar_t = 1.2;
front_x = 10;       // where the pod meets the cover at the front (the ears end at X = 0)

// --- The cover ---
cover_stl = "../stl/top-covers/Top-Cover-Cat-v100.stl";
top_z     = 55.62;
mid_y     = -2.35;
slot_fit  = 0.3;    // around the pod in the cover

$fn = 32;

cw = board_w + 2 * fit;            // cavity
cd = stack + 2 * fit;
ch = board_h;
ow = cw + 2 * wall;                // outside
od = cd + 2 * wall;
oh = floor_t + ch;

// Height of the camera's lower edge above the pod's lowest corner, once tilted.
cam_low = od * sin(tilt) + (floor_t + lens_from_bottom - cam_size / 2) * cos(tilt);
base_z  = top_z + cam_clear - cam_low;                // the pod's lowest corner
// Where the pod's front face crosses the top of the cover, in tilted coordinates:
front_cross = od * cos(tilt) - (top_z - base_z - od * sin(tilt)) * tan(tilt);
back_x  = front_x + front_cross;   // world X of the pod's back-bottom corner
wire_off = -(ow / 2 - 2.6);        // the wires run down the back, on this side

module rounded_box(size, r = 1.5) {
  hull() for (x = [r, size[0] - r], y = [r, size[1] - r])
    translate([x, y, 0]) cylinder(r = r, h = size[2]);
}

// Pod coordinates: facing +X, back-bottom edge on the Y axis, tilted back.
module tilted() { rotate([0, -tilt, 0]) children(); }
// ...placed on the robot, facing the front (-X).
module placed() { translate([back_x, mid_y, base_z]) mirror([1, 0, 0]) children(); }

module box_solid(grow = 0) {
  translate([-grow, -ow / 2 - grow, -grow]) rounded_box([od + 2 * grow, ow + 2 * grow, oh + 2 * grow]);
}

module box_cavity() {
  // the board slides in from the top; the USB-C plug stays reachable
  translate([wall, -cw / 2, floor_t]) cube([cd, cw, ch + 1]);
  // front window: open except a lip at the sides and bottom
  translate([od - wall - 1, -cw / 2 + lip, floor_t + lip]) cube([wall + 2, cw - 2 * lip, ch]);
  // back vents (air, and sound if the microphone faces that way)
  for (y = [-5, 0, 5], z = [12, 17])
    translate([-1, y, floor_t + z]) rotate([0, 90, 0]) cylinder(d = 2.2, h = wall + 2);
  // side vents, above the cover
  for (s = [-1, 1], z = [12, 17])
    translate([wall + cd / 2 - 4, s * (ow / 2 - wall / 2) - wall, floor_t + z]) cube([8, 2 * wall, 2.2]);
}

module skin(extra = 0) {  // the layer of the cover's top
  translate([-100, -100, top_z - 3 - extra]) cube([200, 200, 6 + 2 * extra]);
}

module pod() {
  difference() {
    union() {
      placed() tilted() box_solid();
      // collar resting on the cover, in front of and behind the slot
      intersection() {
        translate([-100, -100, top_z]) cube([200, 200, collar_t]);
        hull() for (dx = [-collar, collar]) translate([dx, 0, 0]) placed() tilted() box_solid();
      }
    }
    placed() tilted() box_cavity();
  }
}

module cover() {
  difference() {
    rotate([90, 0, 0]) import(cover_stl, convexity = 6);
    intersection() {
      skin();
      placed() tilted() union() {
        box_solid(slot_fit);
        // a gap in front of the window: sound and the lower part of the view
        translate([od - 1, -cw / 2 + lip, 0]) cube([4, cw - 2 * lip, oh]);
        // a notch at the back for the 5V and GND wires
        translate([-3.5, wire_off - 1.8, 0]) cube([4, 3.6, oh]);
      }
    }
  }
}

// The board, for the preview only
module board_dummy() {
  tilted() translate([wall + fit, -board_w / 2, floor_t]) {
    color("royalblue") cube([stack - 6, board_w, board_h]);
    color("black") translate([stack - 6, board_w / 2 - cam_size / 2, lens_from_bottom - cam_size / 2])
      cube([6, cam_size, cam_size]);
  }
}

if (part == "pod") {
  // printed on its side: no supports
  translate([0, 0, ow / 2]) rotate([90, 0, 0]) translate([-back_x, -mid_y, -top_z]) pod();
} else if (part == "cover") {
  rotate([-90, 0, 0]) cover();  // the same orientation as the original STL
} else {
  color("orange") cover();
  color("teal") pod();
  placed() board_dummy();
}

echo(str("Pod: sinks ", top_z - base_z, " mm into the body, stands ",
         base_z + od * sin(tilt) + oh * cos(tilt) - top_z, " mm above it"));
