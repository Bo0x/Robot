// Sesame Eye: the small version of the camera holder, for an OV2640 camera on a
// long ribbon cable (about 75 mm). The XIAO ESP32S3 Sense board goes inside the
// body, under a few small holes for its microphone; only the camera module shows,
// in a small "eye" just behind the cat ears, tilted up.
// Also makes the matching top cover (the slot for the eye and the microphone holes).
// Made for Top-Cover-Cat-v100.
//
// Export each part (OpenSCAD 2021 or newer):
//   openscad -D 'part="eye"'      -o Sesame-Eye.stl              sesame-eye.scad
//   openscad -D 'part="cover"'    -o Top-Cover-Cat-v100-Eye.stl  sesame-eye.scad
//   openscad -D 'part="assembly"' -o preview.png                 sesame-eye.scad
//
// Robot coordinates (the original STLs, turned so Z is up here):
//   -X = the front (the face screen, under the cat ears), +X = the back (power
//   switch). The flat top of the cover is at Z = 55.62, its centre line at Y = -2.35.

part = "assembly";  // "eye", "cover" or "assembly"

// --- The camera module (measure yours) ---
cam_w   = 8.5;      // the square camera module, across
cam_t   = 4.0;      // its thickness, from the back to the front of the square part (without the round lens)
lens_d  = 7.2;      // the round lens barrel
flex_w  = 12.5;     // the ribbon cable, at its widest (it must pass through the cover)
fit     = 0.3;

// --- The eye ---
tilt    = 25;       // camera tilted up (degrees), so it sees the kids' arms
wall    = 1.6;
below   = 5;        // how far the eye's channel reaches below the camera (guides the cable)
cam_clear = 1.0;    // camera's lower edge above the cover
collar  = 2;
collar_t = 1.2;
front_x = 4;        // where the eye meets the cover at the front (the ears end at X = 0)

// --- The cover ---
cover_stl = "../stl/top-covers/Top-Cover-Cat-v100.stl";
top_z     = 55.62;
mid_y     = -2.35;
slot_fit  = 0.3;
// microphone holes, over the board (taped under the cover)
mic_x     = 36;     // centre of the board under the cover
mic_area  = [15, 12];
mic_d     = 1.8;

$fn = 32;

chan_w = max(cam_w, flex_w) + 2 * fit;   // channel the camera slides up
chan_t = cam_t + 2 * fit;
ow = chan_w + 2 * wall;
od = chan_t + 2 * wall;
cam_top = below + cam_w + 2 * fit;       // the channel's top (the camera rests against it)
oh = cam_top + wall;

cam_low = (od - wall) * sin(tilt) + below * cos(tilt);  // camera's lower front edge, tilted
base_z  = top_z + cam_clear - cam_low;
front_cross = od * cos(tilt) - (top_z - base_z - od * sin(tilt)) * tan(tilt);
back_x  = front_x + front_cross;

module rounded_box(size, r = 1.2) {
  hull() for (x = [r, size[0] - r], y = [r, size[1] - r])
    translate([x, y, 0]) cylinder(r = r, h = size[2]);
}

module tilted() { rotate([0, -tilt, 0]) children(); }
module placed() { translate([back_x, mid_y, base_z]) mirror([1, 0, 0]) children(); }

module box_solid(grow = 0) {
  translate([-grow, -ow / 2 - grow, -grow]) rounded_box([od + 2 * grow, ow + 2 * grow, oh + 2 * grow]);
}

module box_cavity() {
  // the camera and its cable slide up from below, the cable going down into the body
  translate([wall, -chan_w / 2, -1]) cube([chan_t, chan_w, cam_top + 1]);
  // the lens looks out of a slot in the front, open at the bottom so it slides in
  lens_z = cam_top - fit - cam_w / 2;
  translate([od - wall - 1, 0, 0]) rotate([0, 90, 0]) {
    translate([-lens_z, 0, 0]) cylinder(d = lens_d + 2 * fit, h = wall + 2);
    translate([-lens_z, -(lens_d / 2 + fit), 0]) cube([lens_z + 1, lens_d + 2 * fit, wall + 2]);
  }
}

module skin() { translate([-100, -100, top_z - 3]) cube([200, 200, 6]); }

module eye() {
  difference() {
    union() {
      placed() tilted() box_solid();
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
    intersection() { skin(); placed() tilted() box_solid(slot_fit); }
    for (i = [-3 : 3], j = [-2 : 2]) {
      x = mic_x + (i + (j % 2 == 0 ? 0 : 0.5)) * 3.2;
      y = mid_y + j * 2.8;
      if (abs(x - mic_x) <= mic_area[0] / 2 && abs(y - mid_y) <= mic_area[1] / 2)
        translate([x, y, top_z - 5]) cylinder(d = mic_d, h = 10, $fn = 16);
    }
  }
}

// The camera and the board, for the preview only
module dummies() {
  placed() tilted() translate([wall + fit, -cam_w / 2, below + fit]) {
    color("dimgray") cube([cam_t, cam_w, cam_w]);
    color("black") translate([cam_t, cam_w / 2, cam_w / 2]) rotate([0, 90, 0]) cylinder(d = lens_d, h = 2.5);
  }
  color("royalblue", 0.8) translate([mic_x - 10.5, mid_y - 8.9, top_z - 1.27 - 3 - 9]) cube([21, 17.8, 9]);
}

if (part == "eye") {
  // printed on its side: no supports
  translate([0, 0, ow / 2]) rotate([90, 0, 0]) translate([-back_x, -mid_y, -top_z]) eye();
} else if (part == "cover") {
  rotate([-90, 0, 0]) cover();
} else {
  color("orange") cover();
  color("teal") eye();
  dummies();
}

echo(str("Eye: ", ow, " mm wide, sinks ", top_z - base_z, " mm into the body, stands ",
         base_z + od * sin(tilt) + oh * cos(tilt) - top_z, " mm above it"));
