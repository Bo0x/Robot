#pragma once
// ======================================================================
// Sesame Head settings: fill these in before flashing.
// ======================================================================

// Your home Wi-Fi (2.4 GHz), the same network as the robot and the PC.
#define HEAD_WIFI_SSID   ""
#define HEAD_WIFI_PASS   ""

// The head's name on the network: Sesame Brain finds it at sesame-head.local.
#define HEAD_HOSTNAME    "sesame-head"

// Optional password for the camera and microphone. Empty = any device on your
// home network can connect (like a baby monitor). If you set one, give the same
// to Sesame Brain: SESAME_HEAD_KEY in start.bat. Letters and digits only.
#define HEAD_KEY         ""

// Microphone loudness (1-64). Raise it if Sesame doesn't hear the kids from
// across the room; lower it if the level meter on the head's page often hits
// the top while nobody talks.
#define MIC_GAIN         8

// Turn the picture the right way up, depending on how the board is mounted.
// Check on the head's web page (http://sesame-head.local).
// CAMERA_ROTATE: 0, 90, 180 or 270 degrees clockwise (sideways pictures; the
// PC turns them). CAMERA_VFLIP / CAMERA_HMIRROR: 1 to flip or mirror it.
#define CAMERA_ROTATE    0
#define CAMERA_VFLIP     0
#define CAMERA_HMIRROR   0
