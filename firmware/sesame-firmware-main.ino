// Sesame Robot firmware 2.2 (2.1: optional speaker; 2.2: robot noises and
// saved voice clips that play without the PC)
//
//
// What's new compared to 1.x:
//   - Non-blocking motion: moves never freeze the web server, Stop works at any
//     time, and commands switch instantly.
//   - Tricks are data (movement-sequences.h); new moves can be uploaded as JSON
//     and saved on the robot (POST /api/moves) - no reflashing.
//   - Steerable walking: any mix of speed and turn (POST /api/walk), with an
//     optional duration so the robot stops by itself.
//   - Direct joint control with safety limits (POST /api/joints), used by "copy me".
//   - Settings and servo calibration are saved on the robot.
//   - Optional: battery monitoring, firmware updates over Wi-Fi, remembered Wi-Fi.
//   - Safer: unique Wi-Fi password per robot, all inputs validated.
//
// Libraries (Arduino Library Manager): ESP32Servo, Adafruit GFX, Adafruit SSD1306.
// Everything else comes with the ESP32 board package.

#include <WiFi.h>
#include <WebServer.h>
#include <DNSServer.h>
#include <ESPmDNS.h>
#include <Wire.h>
#include <ESP32Servo.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Preferences.h>
#include <LittleFS.h>
#include <ArduinoOTA.h>
#include <vector>
#include "board-config.h"
#include "face-bitmaps.h"
#include "motion.h"
#include "movement-sequences.h"
#include "captive-portal.h"
#include "speaker.h"

#define FIRMWARE_VERSION "2.2"

// --- Access Point Configuration ---
// The network the robot creates. Leave AP_PASS empty to give this robot its own
// random password, created on first boot, saved, and shown on the robot's screen.
// Or set your own (at least 8 characters).
#define AP_SSID  "Sesame-Controller"
#define AP_PASS  ""

// --- Home Wi-Fi (optional) ---
// Fill these in to join your home network at boot, or use Settings > Wi-Fi in
// the robot's web page and tick "Remember this network".
#define NETWORK_SSID ""
#define NETWORK_PASS ""
#define ENABLE_NETWORK_MODE false  // set to true to use NETWORK_SSID / NETWORK_PASS

// --- Firmware updates over Wi-Fi ---
// When true, the robot shows up as a network port in Arduino IDE
// (Tools > Port). The upload password is the robot's Wi-Fi password.
#define ENABLE_OTA true

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET -1
#define OLED_I2C_ADDR 0x3C

static const uint8_t MAX_CUSTOM_MOVES = 16;
static const unsigned long FACE_HOLD_MS = 8000;  // face-only API commands, then back to idle

DNSServer dnsServer;
const byte DNS_PORT = 53;

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);
bool displayOk = false;
WebServer server(80);
Preferences prefs;
MotionController motion;

// --- Settings (saved on the robot) ---
struct Settings {
  uint16_t frameDelay = 100;       // pause between walking steps (ms)
  uint16_t motorCurrentDelay = 20; // gap between servo movements (ms)
  uint8_t motorSpeed = 0;          // 0 = fast (original), 1 = medium, 2 = slow
  uint8_t faceFps = 8;
  bool relaxAtRest = true;         // let the servos go limp after "rest"
  uint8_t volume = 60;             // speaker volume 0-100 (only with a speaker)
  bool moveSounds = true;          // noise or saved clip with moves from the web page / serial
  int8_t subtrim[8] = {0, 0, 0, 0, 0, 0, 0, 0};
};
Settings settings;
static const char* const SPEED_NAMES[] = {"fast", "medium", "slow"};
static const float SPEED_DPS[] = {0, 450, 180};

// Kept for moves written the old way (legacy-moves.h): name of what's running.
String currentCommand = "";

// --- Faces ---
String currentFaceName = "default";
const unsigned char* const* currentFaceFrames = nullptr;
uint8_t currentFaceFrameCount = 0;
uint8_t currentFaceFrameIndex = 0;
unsigned long lastFaceFrameMs = 0;
FaceAnimMode currentFaceMode = FACE_ANIM_LOOP;
int8_t faceFrameDirection = 1;
bool faceAnimFinished = false;
int currentFaceFps = 0;
bool idleActive = false;
bool idleBlinkActive = false;
unsigned long nextIdleBlinkMs = 0;
uint8_t idleBlinkRepeatsLeft = 0;
unsigned long faceHoldUntil = 0;
String faceBeforeHold = "";
FaceAnimMode modeBeforeHold = FACE_ANIM_LOOP;
bool idleBeforeHold = false;

// --- WiFi info scrolling ---
unsigned long lastInputTime = 0;
bool firstInputReceived = false;
bool showingWifiInfo = false;
int wifiScrollPos = 0;
unsigned long lastWifiScrollMs = 0;
String wifiInfoText = "";

// --- Network ---
String apPassword = "";
bool networkConnected = false;
IPAddress networkIP;
String deviceHostname = "sesame-robot";
bool mdnsOk = false;
bool otaStarted = false;

// Runtime WiFi provisioning (web UI) - the connect attempt runs as a state
// machine driven from loop() so HTTP handlers never block the captive portal.
enum WifiSetupState { WIFI_SETUP_IDLE, WIFI_SETUP_QUEUED, WIFI_SETUP_CONNECTING };
WifiSetupState wifiSetupState = WIFI_SETUP_IDLE;
String wifiSetupSsid = "";
String wifiSetupPass = "";
bool wifiSetupRemember = false;
String wifiSetupError = "";          // result of the last finished attempt ("" = none/success)
unsigned long wifiSetupQueuedMs = 0;
unsigned long wifiSetupStartMs = 0;
bool wifiRestoreApOnly = false;      // drop the station iface again after an AP-only scan
const uint32_t WIFI_CONNECT_TIMEOUT_MS = 15000;
const uint32_t WIFI_SETUP_START_DELAY_MS = 300;  // let the HTTP response flush before the AP channel may hop

// --- Servos ---
Servo servos[8];
bool servoAttached[8] = {false, false, false, false, false, false, false, false};

// --- Custom moves (uploaded as JSON, saved in flash) ---
std::vector<CustomMove> customMoves;
bool fsOk = false;

// --- Battery ---
float batteryVolts = 0;  // 0 = not measured / running on USB
bool batteryLow = false;
bool batteryCritical = false;

// --- Legacy (blocking) moves ---
bool legacyRunning = false;
bool legacyAbort = false;
int pendingLegacy = -1;
String legacyName = "";
String queuedAfterLegacy = "";

// Helpers available to legacy-moves.h
void setServoAngle(uint8_t channel, int angle);
void delayWithFace(unsigned long ms);
void setFace(const String& faceName);
void setFaceWithMode(const String& faceName, FaceAnimMode mode);
void runStandPose(int face);
bool pressingCheck(String cmd, int ms);
void enterIdle();
#include "legacy-moves.h"

struct FaceEntry {
  const char* name;
  const unsigned char* const* frames;
  uint8_t maxFrames;
};

static const uint8_t MAX_FACE_FRAMES = 6;

#define MAKE_FACE_FRAMES(name) \
  const unsigned char* const face_##name##_frames[] = { \
    epd_bitmap_##name, epd_bitmap_##name##_1, epd_bitmap_##name##_2, \
    epd_bitmap_##name##_3, epd_bitmap_##name##_4, epd_bitmap_##name##_5 \
  };

#define X(name) MAKE_FACE_FRAMES(name)
FACE_LIST
#undef X
#undef MAKE_FACE_FRAMES

const FaceEntry faceEntries[] = {
#define X(name) { #name, face_##name##_frames, MAX_FACE_FRAMES },
  FACE_LIST
#undef X
  { "default", face_defualt_frames, MAX_FACE_FRAMES }
};

struct FaceFpsEntry {
  const char* name;
  uint8_t fps;
};

const FaceFpsEntry faceFpsEntries[] = {
  { "walk", 1 }, { "rest", 1 }, { "swim", 1 }, { "dance", 1 }, { "wave", 1 },
  { "point", 5 }, { "stand", 1 }, { "cute", 1 }, { "pushup", 1 }, { "freaky", 1 },
  { "bow", 1 }, { "worm", 1 }, { "shake", 1 }, { "shrug", 1 }, { "dead", 2 },
  { "crab", 1 }, { "idle", 1 }, { "idle_blink", 7 }, { "default", 1 },
  // Conversational faces (set by the API - no auto-animation)
  { "happy", 1 }, { "talk_happy", 1 }, { "sad", 1 }, { "talk_sad", 1 },
  { "angry", 1 }, { "talk_angry", 1 }, { "surprised", 1 }, { "talk_surprised", 1 },
  { "sleepy", 1 }, { "talk_sleepy", 1 }, { "love", 1 }, { "talk_love", 1 },
  { "excited", 1 }, { "talk_excited", 1 }, { "confused", 1 }, { "talk_confused", 1 },
  { "thinking", 1 }, { "talk_thinking", 1 },
};

// Prototypes
enum CmdResult { CMD_OK, CMD_UNKNOWN, CMD_LOW_BATTERY };
CmdResult runCommand(const String& cmd);
void updateFaceBitmap(const unsigned char* bitmap);
void setFaceMode(FaceAnimMode mode);
void updateAnimatedFace();
void exitIdle();
void updateIdleBlink();
int getFaceFpsForName(const String& faceName);
bool faceExists(const char* name);
void updateWifiInfoScroll();
void recordInput();
bool connectToWifi(const String& ssid, const String& pass, uint32_t timeoutMs);
String jsonEscape(const String& s);
bool startMdns();
void announceNetwork(const String& ssid);
void setApOnlyInfoText();
void showWifiInfoNow();
void updateWifiSetup();
void finishWifiSetup(const String& err);
void handleSerial();
void loadSettings();
void saveSettings();
void applySettings();
void loadCustomMoves();
String activityName();

// ======================================================================
// Hardware callbacks for the motion system
// ======================================================================

void writeServoHw(uint8_t ch, int angle) {
  if (ch >= 8) return;
  if (!servoAttached[ch]) {
    servos[ch].setPeriodHertz(50);
    servos[ch].attach(SERVO_PINS[ch], 732, 2929);  // 0-180 deg -> approx. 732-2929 us
    servoAttached[ch] = true;
  }
  servos[ch].write(constrain(angle + settings.subtrim[ch], 0, 180));
}

void relaxServosHw() {
  for (uint8_t i = 0; i < 8; i++) {
    if (servoAttached[i]) {
      servos[i].detach();
      servoAttached[i] = false;
    }
  }
}

void cbSetFace(const char* name, uint8_t mode) {
  setFaceWithMode(String(name), (FaceAnimMode)mode);
}

void cbEnterIdle() {
  enterIdle();
}

// ======================================================================
// Commands
// ======================================================================

int findCustomMove(const String& name) {
  for (size_t i = 0; i < customMoves.size(); i++) {
    if (name == customMoves[i].name.c_str()) return (int)i;
  }
  return -1;
}

int findLegacyMove(const String& name) {
  for (int i = 0; LEGACY_MOVES[i].name != nullptr; i++) {
    if (name == LEGACY_MOVES[i].name) return i;
  }
  return -1;
}

bool isWalkCommand(const String& cmd) {
  return cmd == "forward" || cmd == "backward" || cmd == "left" || cmd == "right";
}

bool commandExists(const String& cmd) {
  return cmd == "stop" || isWalkCommand(cmd) || findBuiltinMove(cmd.c_str()) != nullptr ||
         findCustomMove(cmd) >= 0 || findLegacyMove(cmd) >= 0;
}

// Moves that are allowed even when the battery is nearly empty.
bool isLowPowerCommand(const String& cmd) {
  return cmd == "stop" || cmd == "rest" || cmd == "stand" || cmd == "dead";
}

String activityName() {
  if (legacyRunning) return legacyName;
  return String(motion.activity());
}

CmdResult runCommand(const String& cmd) {
  unsigned long now = millis();
  if (!commandExists(cmd)) return CMD_UNKNOWN;
  recordInput();

  if (cmd == "stop") {
    pendingLegacy = -1;
    if (legacyRunning) {
      legacyAbort = true;
      queuedAfterLegacy = "";
    }
    motion.stop(now);
    speakerStop();  // "stop" also means "be quiet"
    return CMD_OK;
  }
  if (batteryCritical && !isLowPowerCommand(cmd)) return CMD_LOW_BATTERY;

  if (legacyRunning) {  // finish the running legacy move quickly, then do this
    legacyAbort = true;
    queuedAfterLegacy = cmd;
    return CMD_OK;
  }

  exitIdle();
  faceHoldUntil = 0;

  if (cmd == "forward") motion.walk(1, 0, 0, now);
  else if (cmd == "backward") motion.walk(-1, 0, 0, now);
  else if (cmd == "left") motion.walk(0, 1, 0, now);
  else if (cmd == "right") motion.walk(0, -1, 0, now);
  else if (const BuiltinMove* m = findBuiltinMove(cmd.c_str())) {
    motion.play(m->name, m->steps, m->count, motion.trickSpeedDps, m->flags, now);
  } else {
    int c = findCustomMove(cmd);
    if (c >= 0) {
      const CustomMove& m = customMoves[c];
      float speed = m.speedDps > 0 ? m.speedDps : motion.trickSpeedDps;
      motion.play(m.name.c_str(), m.steps.data(), (uint16_t)m.steps.size(), speed, m.flags, now);
    } else {
      motion.halt();
      pendingLegacy = findLegacyMove(cmd);
    }
  }
  return CMD_OK;
}

// Custom moves live in a vector that the sequencer reads from: before changing
// it, make sure none of them is playing.
void stopCustomMovePlayback() {
  String act = String(motion.activity());
  if (findCustomMove(act) >= 0) {
    motion.halt();
    motion.play("stand", STAND_STEPS, STAND_STEP_COUNT, 0, 0, millis());
  }
}

void sendCmdResult(CmdResult r, bool json) {
  if (r == CMD_OK) {
    server.send(200, json ? "application/json" : "text/plain", json ? "{\"status\":\"ok\"}" : "OK");
  } else if (r == CMD_LOW_BATTERY) {
    server.send(503, json ? "application/json" : "text/plain",
                json ? "{\"error\":\"Battery too low - charge me!\"}" : "Battery too low");
  } else {
    server.send(400, json ? "application/json" : "text/plain",
                json ? "{\"error\":\"Unknown command\"}" : "Unknown command");
  }
}

// ======================================================================
// Sounds without the PC: saved clips and robot noises (speaker.h)
// ======================================================================

static const char* const CLIP_UPLOAD_TMP = "/clip-upload.tmp";  // a clip while it arrives

bool clipExists(const char* name) {
  return fsOk && validClipName(name) && LittleFS.exists(clipPath(name));
}

// Plays a saved clip, or else a robot noise, with that name.
bool playSound(const String& name) {
  if (clipExists(name.c_str())) return speakerPlayClip(name.c_str());
  return speakerEffect(name.c_str());
}

// The sound for a move or event ("wave", "boot", "lowbattery"): a saved clip
// with that name if there is one, else the matching robot noise.
void playReaction(const String& event) {
  if (!speakerAvailable()) return;
  if (clipExists(event.c_str())) {
    speakerPlayClip(event.c_str());
    return;
  }
  const char* fx = reactionEffect(event.c_str());
  if (fx) speakerEffect(fx);
}

// A move started from the web page or the serial console: add its sound.
// (Moves from Sesame Brain don't: it does its own talking.)
CmdResult runCommandWithSound(const String& cmd) {
  CmdResult r = runCommand(cmd);
  if (r == CMD_OK && settings.moveSounds) playReaction(cmd);
  return r;
}

// ======================================================================
// Legacy (blocking) moves - see legacy-moves.h
// ======================================================================

void legacyService() {
  server.handleClient();
  dnsServer.processNextRequest();
  updateAnimatedFace();
  motion.engine.update(millis());
  delay(1);
}

void setServoAngle(uint8_t channel, int angle) {
  if (legacyAbort || channel >= 8) return;
  motion.engine.speedDps = 0;
  motion.engine.setTarget(channel, angle);
  while (!legacyAbort && !motion.engine.settled(millis())) legacyService();
}

void delayWithFace(unsigned long ms) {
  unsigned long start = millis();
  while (!legacyAbort && millis() - start < ms) legacyService();
}

bool pressingCheck(String cmd, int ms) {
  (void)cmd;
  delayWithFace(ms > 0 ? (unsigned long)ms : 0);
  return !legacyAbort;
}

void runStandPose(int face) {
  if (face == 1) setFaceWithMode("stand", FACE_ANIM_ONCE);
  setServoAngle(R1, 135); setServoAngle(R2, 45);
  setServoAngle(L1, 45);  setServoAngle(L2, 135);
  setServoAngle(R4, 0);   setServoAngle(R3, 180);
  setServoAngle(L3, 0);   setServoAngle(L4, 180);
  if (face == 1) enterIdle();
}

void runPendingLegacy() {
  if (pendingLegacy < 0) return;
  int i = pendingLegacy;
  pendingLegacy = -1;
  legacyRunning = true;
  legacyAbort = false;
  legacyName = LEGACY_MOVES[i].name;
  currentCommand = legacyName;
  LEGACY_MOVES[i].run();
  legacyRunning = false;
  legacyName = "";
  currentCommand = "";
  bool aborted = legacyAbort;
  legacyAbort = false;
  if (queuedAfterLegacy.length() > 0) {
    String next = queuedAfterLegacy;
    queuedAfterLegacy = "";
    runCommand(next);
  } else if (aborted && !motion.busy()) {
    motion.play("stand", STAND_STEPS, STAND_STEP_COUNT, 0, 0, millis());
  }
}

// ======================================================================
// Settings (saved in flash with Preferences)
// ======================================================================

void applySettings() {
  motion.frameDelay = settings.frameDelay;
  motion.engine.staggerMs = settings.motorCurrentDelay;
  motion.trickSpeedDps = SPEED_DPS[settings.motorSpeed];
  motion.relaxAtRest = settings.relaxAtRest;
  speakerSetVolume(settings.volume);
}

void loadSettings() {
  settings.frameDelay = (uint16_t)constrain(prefs.getInt("fd", 100), 20, 1000);
  settings.motorCurrentDelay = (uint16_t)constrain(prefs.getInt("mcd", 20), 0, 200);
  settings.motorSpeed = (uint8_t)constrain(prefs.getInt("spd", 0), 0, 2);
  settings.faceFps = (uint8_t)constrain(prefs.getInt("fps", 8), 1, 30);
  settings.relaxAtRest = prefs.getBool("relax", true);
  settings.volume = (uint8_t)constrain(prefs.getInt("vol", 60), 0, 100);
  settings.moveSounds = prefs.getBool("msnd", true);
  int8_t trim[8];
  if (prefs.getBytesLength("trim") == sizeof(trim) && prefs.getBytes("trim", trim, sizeof(trim)) == sizeof(trim)) {
    for (int i = 0; i < 8; i++) settings.subtrim[i] = (int8_t)constrain(trim[i], -90, 90);
  }
  applySettings();
}

void saveSettings() {
  prefs.putInt("fd", settings.frameDelay);
  prefs.putInt("mcd", settings.motorCurrentDelay);
  prefs.putInt("spd", settings.motorSpeed);
  prefs.putInt("fps", settings.faceFps);
  prefs.putBool("relax", settings.relaxAtRest);
  prefs.putInt("vol", settings.volume);
  prefs.putBool("msnd", settings.moveSounds);
  prefs.putBytes("trim", settings.subtrim, sizeof(settings.subtrim));
}

// ======================================================================
// Custom moves storage (LittleFS)
// ======================================================================

bool faceExists(const char* name) {
  for (size_t i = 0; i < sizeof(faceEntries) / sizeof(faceEntries[0]); i++) {
    if (strcmp(faceEntries[i].name, name) == 0) return faceEntries[i].frames[0] != nullptr;
  }
  return false;
}

bool nameTaken(const char* name) {
  return isReservedMoveName(name) || findLegacyMove(String(name)) >= 0;
}

// Parse a move and add or replace it in memory. Returns "" on success.
String addCustomMove(const String& body) {
  JsonValue root;
  std::string err;
  if (!jsonParse(body.c_str(), body.length(), root, &err)) return String(err.c_str());
  CustomMove move;
  if (!parseCustomMove(root, faceExists, nameTaken, move, err)) return String(err.c_str());
  int existing = findCustomMove(String(move.name.c_str()));
  if (existing < 0 && customMoves.size() >= MAX_CUSTOM_MOVES) return "too many custom moves (max 16)";
  stopCustomMovePlayback();
  if (existing >= 0) customMoves[existing] = move;
  else customMoves.push_back(move);
  return "";
}

String movePath(const String& name) {
  return "/moves/" + name + ".json";
}

void loadCustomMoves() {
  fsOk = LittleFS.begin(true);
  if (!fsOk) {
    Serial.println("LittleFS unavailable: custom moves won't be saved.");
    return;
  }
  if (!LittleFS.exists("/moves")) LittleFS.mkdir("/moves");
  if (!LittleFS.exists("/sounds")) LittleFS.mkdir("/sounds");
  LittleFS.remove(CLIP_UPLOAD_TMP);  // left over from an upload cut short
  File dir = LittleFS.open("/moves");
  if (!dir || !dir.isDirectory()) return;
  File f = dir.openNextFile();
  while (f) {
    if (!f.isDirectory()) {
      String body = f.readString();
      String err = addCustomMove(body);
      Serial.print("Custom move ");
      Serial.print(f.name());
      Serial.println(err.length() ? (" skipped: " + err) : String(" loaded"));
    }
    f = dir.openNextFile();
  }
}

// ======================================================================
// Web handlers
// ======================================================================

void handleRoot() {
  server.send(200, "text/html", index_html);
}

void handleCommandWeb() {
  // Commands start immediately and never block, so the reply is instant.
  if (server.hasArg("pose")) {
    sendCmdResult(runCommandWithSound(server.arg("pose")), false);
  } else if (server.hasArg("go")) {
    sendCmdResult(runCommandWithSound(server.arg("go")), false);
  } else if (server.hasArg("stop")) {
    sendCmdResult(runCommand("stop"), false);
  } else if (server.hasArg("motor") && server.hasArg("value")) {
    // Manual motor sliders: full range (for calibration), no safety limits.
    String motorArg = server.arg("motor");
    int motorNum = motorArg.toInt();
    int servoIdx = servoIndexFromName(motorArg.c_str());
    if (servoIdx < 0 && motorNum >= 1 && motorNum <= 8) servoIdx = motorNum - 1;
    int angle = server.arg("value").toInt();
    if (servoIdx < 0 || angle < 0 || angle > 180) {
      server.send(400, "text/plain", "Invalid motor or angle");
      return;
    }
    if (legacyRunning) legacyAbort = true;
    int16_t angles[8] = {KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP};
    angles[servoIdx] = angle;
    exitIdle();
    motion.puppet(angles, 0, false, millis());
    recordInput();
    server.send(200, "text/plain", "OK");
  } else {
    server.send(400, "text/plain", "Bad Args");
  }
}

String settingsJson() {
  String json = "{";
  json += "\"frameDelay\":" + String(settings.frameDelay);
  json += ",\"motorCurrentDelay\":" + String(settings.motorCurrentDelay);
  json += ",\"motorSpeed\":\"" + String(SPEED_NAMES[settings.motorSpeed]) + "\"";
  json += ",\"faceFps\":" + String(settings.faceFps);
  json += ",\"relaxAtRest\":" + String(settings.relaxAtRest ? "true" : "false");
  json += ",\"volume\":" + String(settings.volume);
  json += ",\"speaker\":" + String(speakerAvailable() ? "true" : "false");
  json += ",\"moveSounds\":" + String(settings.moveSounds ? "true" : "false");
  json += ",\"subtrim\":[";
  for (int i = 0; i < 8; i++) {
    if (i) json += ",";
    json += String(settings.subtrim[i]);
  }
  json += "]}";
  return json;
}

void handleGetSettings() {
  server.send(200, "application/json", settingsJson());
}

// Every value is range-checked: a bad value is clamped, never trusted.
void handleSetSettings() {
  if (server.hasArg("frameDelay")) settings.frameDelay = (uint16_t)constrain(server.arg("frameDelay").toInt(), 20, 1000);
  if (server.hasArg("motorCurrentDelay")) settings.motorCurrentDelay = (uint16_t)constrain(server.arg("motorCurrentDelay").toInt(), 0, 200);
  if (server.hasArg("faceFps")) settings.faceFps = (uint8_t)constrain(server.arg("faceFps").toInt(), 1, 30);
  if (server.hasArg("motorSpeed")) {
    String s = server.arg("motorSpeed");
    for (uint8_t i = 0; i < 3; i++) {
      if (s == SPEED_NAMES[i]) settings.motorSpeed = i;
    }
  }
  if (server.hasArg("relaxAtRest")) settings.relaxAtRest = server.arg("relaxAtRest") == "1" || server.arg("relaxAtRest") == "true";
  if (server.hasArg("volume")) settings.volume = (uint8_t)constrain(server.arg("volume").toInt(), 0, 100);
  if (server.hasArg("moveSounds")) settings.moveSounds = server.arg("moveSounds") == "1" || server.arg("moveSounds") == "true";
  for (int i = 0; i < 8; i++) {
    String key = "trim" + String(i);
    if (server.hasArg(key)) settings.subtrim[i] = (int8_t)constrain(server.arg(key).toInt(), -90, 90);
  }
  applySettings();
  saveSettings();
  // Re-apply calibration to servos that are holding a position.
  for (uint8_t i = 0; i < 8; i++) {
    if (servoAttached[i]) writeServoHw(i, motion.engine.position(i));
  }
  server.send(200, "application/json", settingsJson());
}

// GET /api/status
void handleGetStatus() {
  String json = "{";
  json += "\"currentCommand\":\"" + jsonEscape(activityName()) + "\",";
  json += "\"busy\":" + String((motion.busy() || legacyRunning) ? "true" : "false") + ",";
  json += "\"currentFace\":\"" + jsonEscape(currentFaceName) + "\",";
  json += "\"firmware\":\"" FIRMWARE_VERSION "\",";
  json += "\"networkConnected\":" + String(networkConnected ? "true" : "false") + ",";
  json += "\"apIP\":\"" + WiFi.softAPIP().toString() + "\"";
  if (networkConnected) {
    json += ",\"networkIP\":\"" + networkIP.toString() + "\"";
  }
  if (BATTERY_ADC_PIN >= 0) {
    json += ",\"battery\":{\"volts\":" + String(batteryVolts, 2);
    json += ",\"low\":" + String(batteryLow ? "true" : "false");
    json += ",\"critical\":" + String(batteryCritical ? "true" : "false") + "}";
  }
  json += ",\"audio\":{\"speaker\":" + String(speakerAvailable() ? "true" : "false");
  json += ",\"playing\":" + String(speakerIsPlaying() ? "true" : "false");
  json += ",\"volume\":" + String(settings.volume) + ",\"port\":" + String(AUDIO_PORT) + "}";
  json += "}";
  server.send(200, "application/json", json);
}

bool readJsonBody(JsonValue& root) {
  if (server.method() != HTTP_POST) {
    server.send(405, "application/json", "{\"error\":\"Method not allowed\"}");
    return false;
  }
  String body = server.arg("plain");
  std::string err;
  if (!jsonParse(body.c_str(), body.length(), root, &err) || !root.isObj()) {
    String msg = err.length() ? String(err.c_str()) : String("expected a JSON object");
    server.send(400, "application/json", "{\"error\":\"" + jsonEscape(msg) + "\"}");
    return false;
  }
  return true;
}

void sendError(int code, const String& msg) {
  server.send(code, "application/json", "{\"error\":\"" + jsonEscape(msg) + "\"}");
}

// POST /api/command {"command":"dance"} or {"face":"happy"} or both.
// Optional "sound": true (the move's own sound) or a sound name ("giggle").
void handleApiCommand() {
  JsonValue root;
  if (!readJsonBody(root)) return;
  const JsonValue* cmd = root.get("command");
  const JsonValue* face = root.get("face");
  const JsonValue* sound = root.get("sound");
  if (sound && !sound->isBool() && !sound->isStr()) {
    sendError(400, "sound must be true or a sound name");
    return;
  }
  if (face && (!face->isStr() || !faceExists(face->s.c_str()))) {
    sendError(400, "Unknown face");
    return;
  }
  if (cmd && !cmd->isStr()) {
    sendError(400, "command must be a string");
    return;
  }
  if (!cmd && !face) {
    sendError(400, "Missing command field");
    return;
  }
  if (!cmd) {  // face only: show it for a while, then back to the previous face
    if (faceHoldUntil == 0) {
      faceBeforeHold = currentFaceName;
      modeBeforeHold = currentFaceMode;
      idleBeforeHold = idleActive;
    }
    exitIdle();
    setFace(String(face->s.c_str()));
    faceHoldUntil = millis() + FACE_HOLD_MS;
    recordInput();
    server.send(200, "application/json", "{\"status\":\"ok\",\"message\":\"Face updated\"}");
    return;
  }
  CmdResult r = runCommand(String(cmd->s.c_str()));
  if (r == CMD_OK && face) setFace(String(face->s.c_str()));
  if (r == CMD_OK && sound) {
    if (sound->isStr()) playSound(String(sound->s.c_str()));
    else if (sound->b) playReaction(String(cmd->s.c_str()));
  }
  sendCmdResult(r, true);
}

// POST /api/walk {"speed":0.5,"turn":-0.2,"ms":2000}
// speed -1..1 (backward..forward), turn -1..1 (right..left), ms 0 = until stopped.
void handleWalk() {
  JsonValue root;
  if (!readJsonBody(root)) return;
  const JsonValue* speed = root.get("speed");
  const JsonValue* turn = root.get("turn");
  const JsonValue* ms = root.get("ms");
  if ((speed && !speed->isNum()) || (turn && !turn->isNum()) || (ms && (!ms->isNum() || ms->n < 0 || ms->n > 60000))) {
    sendError(400, "speed and turn must be numbers from -1 to 1, ms from 0 to 60000");
    return;
  }
  if (batteryCritical) {
    sendCmdResult(CMD_LOW_BATTERY, true);
    return;
  }
  if (legacyRunning) legacyAbort = true;
  exitIdle();
  faceHoldUntil = 0;
  recordInput();
  motion.walk(speed ? (float)speed->n : 0, turn ? (float)turn->n : 0, ms ? (uint32_t)ms->n : 0, millis());
  server.send(200, "application/json", "{\"status\":\"ok\"}");
}

// POST /api/joints {"R3":120,"L3":60,"speed":300,"face":"happy"}
// Joints are clamped to safe ranges. speed in degrees/second (0 = instant).
void handleJoints() {
  JsonValue root;
  if (!readJsonBody(root)) return;
  int16_t angles[8] = {KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP};
  float speed = motion.puppetSpeedDps;
  for (size_t k = 0; k < root.keys.size(); k++) {
    const std::string& key = root.keys[k];
    const JsonValue& v = root.items[k];
    int ch = servoIndexFromName(key.c_str());
    if (ch >= 0 && v.isNum()) {
      angles[ch] = (int16_t)lround(v.n);
    } else if (key == "speed" && v.isNum() && v.n >= 0 && v.n <= 1000) {
      speed = (float)v.n;
    } else if (key == "face" && v.isStr() && faceExists(v.s.c_str())) {
      setFace(String(v.s.c_str()));
    } else {
      sendError(400, "unknown or invalid field: " + String(key.c_str()));
      return;
    }
  }
  if (batteryCritical) {
    sendCmdResult(CMD_LOW_BATTERY, true);
    return;
  }
  if (legacyRunning) legacyAbort = true;
  exitIdle();
  recordInput();
  motion.puppet(angles, speed, true, millis());
  server.send(200, "application/json", "{\"status\":\"ok\"}");
}

// POST /api/audio/tone {"notes":[[880,100],[0,50],[440,300,1760]]}
// [Hz, ms] is a note, 0 Hz a pause, [Hz, ms, toHz] a slide.
void handleAudioTone() {
  JsonValue root;
  if (!readJsonBody(root)) return;
  const JsonValue* notes = root.get("notes");
  if (!notes || !notes->isArr() || notes->items.empty() || notes->items.size() > MAX_TONE_NOTES) {
    sendError(400, "notes must be a list of 1 to 32 [Hz, ms] pairs");
    return;
  }
  ToneNote list[MAX_TONE_NOTES];
  for (size_t i = 0; i < notes->items.size(); i++) {
    const JsonValue& n = notes->items[i];
    bool slide = n.isArr() && n.items.size() == 3;
    if (!n.isArr() || (n.items.size() != 2 && !slide) || !n.items[0].isNum() || !n.items[1].isNum() ||
        n.items[0].n < 0 || n.items[0].n > 8000 || n.items[1].n < 10 || n.items[1].n > 2000 ||
        (slide && (!n.items[2].isNum() || n.items[2].n < 20 || n.items[2].n > 8000))) {
      sendError(400, "each note is [Hz 0-8000, ms 10-2000] or [Hz, ms, slide to Hz 20-8000]");
      return;
    }
    list[i].freq = (uint16_t)n.items[0].n;
    list[i].ms = (uint16_t)n.items[1].n;
    list[i].to = slide ? (uint16_t)n.items[2].n : 0;
  }
  if (!speakerTones(list, notes->items.size())) {
    sendError(503, "no speaker (see board-config.h)");
    return;
  }
  server.send(200, "application/json", "{\"status\":\"ok\"}");
}

// POST /api/audio/stop
void handleAudioStop() {
  speakerStop();
  server.send(200, "application/json", "{\"status\":\"ok\"}");
}

// ----------------------------------------------------------------------
// Sounds: robot noises and saved clips (they play without the PC)
// ----------------------------------------------------------------------

File clipUploadFile;
String clipUploadName;
String clipUploadError;
uint32_t clipUploadBytes = 0;

// Calls fn(name, bytes) for each saved clip.
template <class Fn>
void forEachClip(Fn fn) {
  if (!fsOk) return;
  File dir = LittleFS.open("/sounds");
  if (!dir || !dir.isDirectory()) return;
  File f = dir.openNextFile();
  while (f) {
    String name = f.name();
    name = name.substring(name.lastIndexOf('/') + 1);  // older cores give the full path
    if (!f.isDirectory() && name.endsWith(".wav")) {
      name = name.substring(0, name.length() - 4);
      if (validClipName(name.c_str())) fn(name, (uint32_t)f.size());
    }
    f = dir.openNextFile();
  }
}

int countClips() {
  int n = 0;
  forEachClip([&](const String&, uint32_t) { n++; });
  return n;
}

// Before a clip file is replaced or deleted: make sure it isn't playing.
void quietForFileChange() {
  if (!speakerIsPlaying()) return;
  speakerStop();
  for (int i = 0; i < 50 && speakerIsPlaying(); i++) delay(10);
}

// GET /api/sounds -> robot noises, saved clips and free space.
void handleSounds() {
  String json = "{\"speaker\":" + String(speakerAvailable() ? "true" : "false");
  json += ",\"moveSounds\":" + String(settings.moveSounds ? "true" : "false");
  json += ",\"effects\":[";
  for (uint8_t i = 0; i < SOUND_EFFECT_COUNT; i++) {
    if (i) json += ",";
    json += "\"" + String(SOUND_EFFECTS[i].name) + "\"";
  }
  json += "],\"clips\":[";
  bool first = true;
  forEachClip([&](const String& name, uint32_t bytes) {
    if (!first) json += ",";
    first = false;
    json += "{\"name\":\"" + jsonEscape(name) + "\",\"bytes\":" + String(bytes) + "}";
  });
  json += "],\"maxClips\":" + String(MAX_CLIPS) + ",\"maxClipBytes\":" + String(MAX_CLIP_BYTES);
  if (fsOk) {
    json += ",\"storage\":{\"used\":" + String((uint32_t)LittleFS.usedBytes()) +
            ",\"total\":" + String((uint32_t)LittleFS.totalBytes()) + "}";
  }
  json += "}";
  server.send(200, "application/json", json);
}

// POST /api/sound {"name":"giggle"} plays a saved clip, or else a robot noise.
void handleSoundPlay() {
  JsonValue root;
  if (!readJsonBody(root)) return;
  const JsonValue* name = root.get("name");
  if (!name || !name->isStr()) {
    sendError(400, "Missing name");
    return;
  }
  if (!speakerAvailable()) {
    sendError(503, "no speaker (see board-config.h)");
    return;
  }
  if (!playSound(String(name->s.c_str()))) {
    sendError(404, "no sound with that name");
    return;
  }
  recordInput();
  server.send(200, "application/json", "{\"status\":\"ok\"}");
}

void clipUploadFail(const String& err) {
  if (clipUploadError.length() == 0) clipUploadError = err;
  if (clipUploadFile) clipUploadFile.close();
  if (fsOk) LittleFS.remove(CLIP_UPLOAD_TMP);
}

// POST /api/sounds/upload?name=wave, a WAV file sent as a form upload.
// Received in pieces straight into a file (a clip is too big for memory).
void handleClipUploadData() {
  HTTPUpload& up = server.upload();
  if (up.status == UPLOAD_FILE_START) {
    clipUploadError = "";
    clipUploadBytes = 0;
    clipUploadName = server.arg("name");
    if (!fsOk) clipUploadFail("no file storage on this robot");
    else if (!validClipName(clipUploadName.c_str())) clipUploadFail("name: 1-24 of a-z 0-9 - _");
    else if (!clipExists(clipUploadName.c_str()) && countClips() >= MAX_CLIPS) clipUploadFail("too many clips (max 40)");
    else {
      clipUploadFile = LittleFS.open(CLIP_UPLOAD_TMP, "w");
      if (!clipUploadFile) clipUploadFail("could not create the file");
    }
  } else if (up.status == UPLOAD_FILE_WRITE) {
    if (clipUploadError.length() || !clipUploadFile) return;
    clipUploadBytes += up.currentSize;
    if (clipUploadBytes > MAX_CLIP_BYTES) clipUploadFail("clip too big (max 512 KB)");
    else if (clipUploadFile.write(up.buf, up.currentSize) != up.currentSize) clipUploadFail("the robot's storage is full");
  } else if (up.status == UPLOAD_FILE_END) {
    if (clipUploadFile) clipUploadFile.close();
  } else if (up.status == UPLOAD_FILE_ABORTED) {
    clipUploadFail("upload interrupted");
  }
}

void handleClipUploadDone() {
  if (clipUploadError.length()) {
    String err = clipUploadError;
    clipUploadError = "";
    sendError(err.startsWith("the robot's storage") ? 507 : 400, err);
    return;
  }
  if (!fsOk || !LittleFS.exists(CLIP_UPLOAD_TMP)) {
    sendError(400, "no file received (send it as a form upload)");
    return;
  }
  // Only keep what the speaker can play.
  File f = LittleFS.open(CLIP_UPLOAD_TMP, "r");
  FileSource src = {&f};
  WavFormat fmt;
  std::string err;
  bool ok = f && readWavHeader(src, fmt, err);
  if (f) f.close();
  if (!ok) {
    LittleFS.remove(CLIP_UPLOAD_TMP);
    sendError(400, String("not a playable WAV: ") + err.c_str());
    return;
  }
  String path = clipPath(clipUploadName.c_str());
  quietForFileChange();
  LittleFS.remove(path);
  if (!LittleFS.rename(CLIP_UPLOAD_TMP, path)) {
    LittleFS.remove(CLIP_UPLOAD_TMP);
    sendError(500, "could not save the clip");
    return;
  }
  uint32_t bytesPerSec = (uint32_t)fmt.sampleRate * fmt.channels * 2;
  float secs = bytesPerSec ? (float)fmt.dataBytes / bytesPerSec : 0;
  server.send(200, "application/json", "{\"status\":\"ok\",\"name\":\"" + jsonEscape(clipUploadName) +
              "\",\"bytes\":" + String(clipUploadBytes) + ",\"seconds\":" + String(secs, 1) + "}");
}

// POST /api/sounds/delete {"name":"wave"}
void handleClipDelete() {
  JsonValue root;
  if (!readJsonBody(root)) return;
  const JsonValue* name = root.get("name");
  if (!name || !name->isStr() || !clipExists(name->s.c_str())) {
    sendError(404, "no clip with that name");
    return;
  }
  quietForFileChange();
  LittleFS.remove(clipPath(name->s.c_str()));
  server.send(200, "application/json", "{\"status\":\"ok\"}");
}

// GET /api/moves -> lists; POST /api/moves {move JSON} adds or replaces a custom
// move (saved on the robot unless ?save=0).
void handleMoves() {
  if (server.method() == HTTP_GET) {
    String json = "{\"walk\":[\"forward\",\"backward\",\"left\",\"right\"],\"builtin\":[";
    for (uint8_t i = 0; i < BUILTIN_MOVE_COUNT; i++) {
      if (i) json += ",";
      json += "\"" + String(BUILTIN_MOVES[i].name) + "\"";
    }
    json += "],\"custom\":[";
    for (size_t i = 0; i < customMoves.size(); i++) {
      if (i) json += ",";
      json += "\"" + jsonEscape(String(customMoves[i].name.c_str())) + "\"";
    }
    json += "],\"descriptions\":{";
    bool firstDesc = true;
    for (size_t i = 0; i < customMoves.size(); i++) {
      if (customMoves[i].description.empty()) continue;
      if (!firstDesc) json += ",";
      firstDesc = false;
      json += "\"" + jsonEscape(String(customMoves[i].name.c_str())) + "\":\"" +
              jsonEscape(String(customMoves[i].description.c_str())) + "\"";
    }
    json += "},\"legacy\":[";
    for (int i = 0; LEGACY_MOVES[i].name != nullptr; i++) {
      if (i) json += ",";
      json += "\"" + jsonEscape(String(LEGACY_MOVES[i].name)) + "\"";
    }
    json += "],\"saved\":" + String(fsOk ? "true" : "false") + "}";
    server.send(200, "application/json", json);
    return;
  }
  if (server.method() != HTTP_POST) {
    sendError(405, "Method not allowed");
    return;
  }
  String body = server.arg("plain");
  if (body.length() > 8192) {
    sendError(413, "move too large (max 8 KB)");
    return;
  }
  String err = addCustomMove(body);
  if (err.length()) {
    sendError(400, err);
    return;
  }
  JsonValue root;
  jsonParse(body.c_str(), body.length(), root);
  String name = String(root.get("name")->s.c_str());
  bool save = !(server.hasArg("save") && server.arg("save") == "0");
  bool saved = false;
  if (save && fsOk) {
    File f = LittleFS.open(movePath(name), "w");
    if (f) {
      f.print(body);
      f.close();
      saved = true;
    }
  }
  server.send(200, "application/json",
              "{\"status\":\"ok\",\"name\":\"" + jsonEscape(name) + "\",\"saved\":" + String(saved ? "true" : "false") + "}");
}

// POST /api/moves/delete {"name":"happy_hop"}
void handleMoveDelete() {
  JsonValue root;
  if (!readJsonBody(root)) return;
  const JsonValue* name = root.get("name");
  int idx = name && name->isStr() ? findCustomMove(String(name->s.c_str())) : -1;
  if (idx < 0) {
    sendError(404, "no custom move with that name");
    return;
  }
  stopCustomMovePlayback();
  String n = String(customMoves[idx].name.c_str());
  customMoves.erase(customMoves.begin() + idx);
  if (fsOk) LittleFS.remove(movePath(n));
  server.send(200, "application/json", "{\"status\":\"ok\"}");
}

// Escape a string for embedding in a JSON string literal. Handles backslash,
// double-quote, and control characters (SSIDs are arbitrary octets - a nearby
// network with a newline in its name must not break the whole response).
String jsonEscape(const String& s) {
  String out;
  out.reserve(s.length() + 8);
  for (unsigned int i = 0; i < s.length(); i++) {
    char c = s[i];
    if (c == '\\') out += "\\\\";
    else if (c == '"') out += "\\\"";
    else if ((uint8_t)c < 0x20) {
      char buf[8];
      snprintf(buf, sizeof(buf), "\\u%04x", (uint8_t)c);
      out += buf;
    } else out += c;
  }
  return out;
}

// ======================================================================
// Network
// ======================================================================

// A random password, created once and kept, unless AP_PASS is set.
void setupApPassword() {
  if (strlen(AP_PASS) >= 8) {
    apPassword = AP_PASS;
    return;
  }
  apPassword = prefs.getString("appass", "");
  if (apPassword.length() < 8) {
    const char* alphabet = "abcdefghjkmnpqrstuvwxyz23456789";  // no look-alike characters
    apPassword = "";
    for (int i = 0; i < 8; i++) apPassword += alphabet[esp_random() % strlen(alphabet)];
    prefs.putString("appass", apPassword);
  }
}

// Start (or restart, after MDNS.end()) the mDNS responder. Tracks the result
// in mdnsOk so the API can avoid advertising a .local name that won't resolve.
bool startMdns() {
  mdnsOk = MDNS.begin(deviceHostname.c_str());
  if (mdnsOk) {
    MDNS.addService("http", "tcp", 80);
    if (ENABLE_OTA) {  // lets Arduino IDE list the robot as a network port
      MDNS.addService("arduino", "tcp", 3232);
      MDNS.addServiceTxt("arduino", "tcp", "board", "esp32");
      MDNS.addServiceTxt("arduino", "tcp", "tcp_check", "no");
      MDNS.addServiceTxt("arduino", "tcp", "ssh_upload", "no");
      MDNS.addServiceTxt("arduino", "tcp", "auth_upload", "yes");
    }
    Serial.println("mDNS responder started: http://" + deviceHostname + ".local");
  } else {
    Serial.println("Error setting up mDNS responder!");
  }
  return mdnsOk;
}

// Post-join side effects shared by the boot path and the web provisioning
// path: re-announce mDNS on the new station interface and rebuild the OLED
// scroll text for the joined network.
void announceNetwork(const String& ssid) {
  MDNS.end();
  startMdns();
  wifiInfoText = "AP: " + String(AP_SSID) + " (" + WiFi.softAPIP().toString() +
                 ")  |  Network: " + ssid + " (" + networkIP.toString() + ") or " +
                 deviceHostname + ".local  |  ";
}

// OLED scroll text for AP-only operation (no station connection).
void setApOnlyInfoText() {
  wifiInfoText = "Connect to WiFi: " + String(AP_SSID) + "  |  Pass: " + apPassword +
                 "  |  IP: " + WiFi.softAPIP().toString() + "  |  Captive Portal will auto-open!  |  ";
}

// Force the WiFi info scroll back on, even if the user has already driven the
// robot (recordInput() normally suppresses it permanently). Used after web
// provisioning so the new address is actually visible on the OLED.
void showWifiInfoNow() {
  firstInputReceived = false;
  lastInputTime = millis() - 30000;  // make the idle check pass immediately
  showingWifiInfo = false;           // let updateWifiInfoScroll re-init scroll state
}

// Blocking connect for the BOOT path only (the web server isn't running yet,
// so waiting here is harmless). Keeps the SoftAP alive via WIFI_AP_STA.
// Fast-fails on terminal states (wrong password / SSID not found) and stops
// background retries on failure. The web path uses updateWifiSetup() instead.
bool connectToWifi(const String& ssid, const String& pass, uint32_t timeoutMs) {
  if (ssid.length() == 0) return false;

  Serial.println("Connecting to WiFi network: " + ssid);
  WiFi.mode(WIFI_AP_STA);                 // keep AP up alongside station
  WiFi.setHostname(deviceHostname.c_str());
  WiFi.begin(ssid.c_str(), pass.c_str());

  unsigned long start = millis();
  while ((millis() - start) < timeoutMs) {
    wl_status_t st = WiFi.status();
    if (st == WL_CONNECTED) break;
    // Terminal states - waiting longer won't help.
    if ((millis() - start) > 1000 && (st == WL_CONNECT_FAILED || st == WL_NO_SSID_AVAIL)) break;
    delay(250);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WiFi connect failed.");
    WiFi.disconnect();  // stop the driver retrying bad credentials in the background
    return false;
  }

  networkConnected = true;
  networkIP = WiFi.localIP();
  Serial.print("Connected! IP: ");
  Serial.println(networkIP);
  return true;
}

// Finish a web-initiated connect attempt (success or failure).
void finishWifiSetup(const String& err) {
  wifiSetupError = err;
  wifiSetupPass = "";  // don't keep the password in RAM longer than needed
  wifiSetupState = WIFI_SETUP_IDLE;
}

// Drives the non-blocking web connect from loop(). Also acts as a watchdog
// that keeps the cached networkConnected/networkIP honest if the router
// drops (or restores) the station link later.
void updateWifiSetup() {
  if (wifiSetupState == WIFI_SETUP_IDLE) {
    static unsigned long lastCheckMs = 0;
    if (millis() - lastCheckMs >= 5000) {
      lastCheckMs = millis();
      bool live = (WiFi.status() == WL_CONNECTED);
      if (live != networkConnected) {
        networkConnected = live;
        if (live) {
          networkIP = WiFi.localIP();
          announceNetwork(WiFi.SSID());
        } else {
          Serial.println("Station link lost.");
        }
      }
    }
    return;
  }

  if (wifiSetupState == WIFI_SETUP_QUEUED) {
    // Wait for the HTTP response to reach the client: joining a router on
    // another channel drags the SoftAP with it and deauths AP clients.
    if (millis() - wifiSetupQueuedMs < WIFI_SETUP_START_DELAY_MS) return;
    Serial.println("Connecting to WiFi network: " + wifiSetupSsid);
    WiFi.mode(WIFI_AP_STA);
    WiFi.setHostname(deviceHostname.c_str());
    WiFi.begin(wifiSetupSsid.c_str(), wifiSetupPass.c_str());
    wifiSetupStartMs = millis();
    wifiSetupState = WIFI_SETUP_CONNECTING;
    return;
  }

  // WIFI_SETUP_CONNECTING
  wl_status_t st = WiFi.status();
  if (st == WL_CONNECTED) {
    networkConnected = true;
    networkIP = WiFi.localIP();
    Serial.println("Connected! IP: " + networkIP.toString());
    if (wifiSetupRemember) {  // only when the user explicitly asked for it
      prefs.putString("wssid", wifiSetupSsid);
      prefs.putString("wpass", wifiSetupPass);
    }
    announceNetwork(wifiSetupSsid);
    showWifiInfoNow();
    finishWifiSetup("");
    return;
  }
  // Grace period before trusting terminal states: right after WiFi.begin()
  // the status can still reflect the previous attempt.
  bool terminal = (millis() - wifiSetupStartMs > 1000) &&
                  (st == WL_CONNECT_FAILED || st == WL_NO_SSID_AVAIL);
  if (terminal || (millis() - wifiSetupStartMs) >= WIFI_CONNECT_TIMEOUT_MS) {
    String err = (st == WL_NO_SSID_AVAIL)  ? "Network not found"
               : (st == WL_CONNECT_FAILED) ? "Wrong password or connection rejected"
                                           : "Connection timed out";
    Serial.println("WiFi connect failed: " + err);
    WiFi.disconnect();        // cancel the attempt; stop background retries
    networkConnected = false; // WiFi.begin() already tore down any previous link
    setApOnlyInfoText();      // OLED must not keep advertising a dead network IP
    finishWifiSetup(err);
  }
}

// GET /api/wifi/scan -> {"scanning":true} while the async scan runs, then a
// JSON array of nearby networks (raw; the UI dedups/sorts). Async keeps the
// captive portal responsive - the blocking scan stalls loop() for 2-4s.
void handleWifiScan() {
  int n = WiFi.scanComplete();
  if (n == WIFI_SCAN_RUNNING) {
    server.send(200, "application/json", "{\"scanning\":true}");
    return;
  }
  if (n < 0) {  // no scan results yet -> start one (unless a connect is mid-flight)
    if (wifiSetupState != WIFI_SETUP_IDLE) {
      server.send(200, "application/json", "{\"scanning\":true}");
      return;
    }
    if (WiFi.getMode() == WIFI_AP) {
      WiFi.mode(WIFI_AP_STA);   // station iface must be up to scan
      wifiRestoreApOnly = true; // drop it again once the scan is done
    }
    WiFi.scanNetworks(true /*async*/);
    server.send(200, "application/json", "{\"scanning\":true}");
    return;
  }

  String json = "[";
  json.reserve(n * 64 + 2);
  for (int i = 0; i < n; i++) {
    if (i > 0) json += ",";
    json += "{\"ssid\":\"" + jsonEscape(WiFi.SSID(i)) + "\",";
    json += "\"rssi\":" + String(WiFi.RSSI(i)) + ",";
    json += "\"secure\":" + String(WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "false" : "true") + "}";
  }
  json += "]";
  WiFi.scanDelete();
  // Restore the deliberate AP-only fallback if the scan was the only reason
  // the station interface came up.
  if (wifiRestoreApOnly && wifiSetupState == WIFI_SETUP_IDLE && WiFi.status() != WL_CONNECTED) {
    WiFi.mode(WIFI_AP);
  }
  wifiRestoreApOnly = false;
  server.send(200, "application/json", json);
}

// POST /api/wifi/connect (form: ssid, password, remember=1) -> {"success":true,"pending":true}.
// The attempt itself runs from loop() (updateWifiSetup) so this handler never
// blocks; the UI polls /api/wifi/status for the outcome.
void handleWifiConnect() {
  if (server.method() != HTTP_POST) {
    server.send(405, "application/json", "{\"success\":false,\"error\":\"Method not allowed\"}");
    return;
  }
  String ssid = server.arg("ssid");
  if (ssid.length() == 0 || ssid.length() > 32) {
    server.send(400, "application/json", "{\"success\":false,\"error\":\"SSID required (max 32 characters)\"}");
    return;
  }
  if (server.arg("password").length() > 64) {
    server.send(400, "application/json", "{\"success\":false,\"error\":\"Password too long\"}");
    return;
  }
  if (wifiSetupState != WIFI_SETUP_IDLE) {
    server.send(409, "application/json", "{\"success\":false,\"error\":\"Connection attempt already in progress\"}");
    return;
  }

  wifiSetupSsid = ssid;
  wifiSetupPass = server.arg("password");
  wifiSetupRemember = server.arg("remember") == "1";
  wifiSetupError = "";
  wifiSetupQueuedMs = millis();
  wifiSetupState = WIFI_SETUP_QUEUED;
  wifiRestoreApOnly = false;  // an explicit connect supersedes scan cleanup
  server.send(200, "application/json", "{\"success\":true,\"pending\":true}");
}

// POST /api/wifi/forget - erase the remembered network (takes effect at next boot).
void handleWifiForget() {
  if (server.method() != HTTP_POST) {
    server.send(405, "application/json", "{\"success\":false,\"error\":\"Method not allowed\"}");
    return;
  }
  prefs.remove("wssid");
  prefs.remove("wpass");
  server.send(200, "application/json", "{\"success\":true}");
}

// GET /api/wifi/status -> station state for the Settings panel, including
// in-progress attempts and the last error so the UI can poll for the result.
void handleWifiStatus() {
  bool connected = (WiFi.status() == WL_CONNECTED);
  String json = "{\"connected\":" + String(connected ? "true" : "false");
  json += ",\"connecting\":" + String(wifiSetupState != WIFI_SETUP_IDLE ? "true" : "false");
  if (wifiSetupError.length() > 0) {
    json += ",\"lastError\":\"" + jsonEscape(wifiSetupError) + "\"";
  }
  String saved = prefs.getString("wssid", "");
  if (saved.length() > 0) {
    json += ",\"saved\":\"" + jsonEscape(saved) + "\"";
  }
  if (connected) {
    json += ",\"ssid\":\"" + jsonEscape(WiFi.SSID()) + "\"";
    json += ",\"ip\":\"" + WiFi.localIP().toString() + "\"";
    json += ",\"host\":\"" + deviceHostname + ".local\"";
    json += ",\"mdns\":" + String(mdnsOk ? "true" : "false");
    json += ",\"rssi\":" + String(WiFi.RSSI());
  }
  json += "}";
  server.send(200, "application/json", json);
}

// Unmatched routes: JSON 404 for API paths (a typo'd /api/* URL must not get
// 200 + portal HTML), captive-portal redirect for everything else.
void handleNotFound() {
  if (server.uri().startsWith("/api/")) {
    server.send(404, "application/json", "{\"error\":\"Not found\"}");
    return;
  }
  handleRoot();
}

void setupOta() {
  if (!ENABLE_OTA) return;
  ArduinoOTA.setHostname(deviceHostname.c_str());
  ArduinoOTA.setPassword(apPassword.c_str());
  ArduinoOTA.setMdnsEnabled(false);  // we announce it ourselves in startMdns()
  ArduinoOTA.onStart([]() {
    speakerStop();
    motion.relax();
    if (displayOk) {
      display.clearDisplay();
      display.setCursor(0, 0);
      display.println(F("Updating firmware..."));
      display.display();
    }
  });
  ArduinoOTA.begin();
  otaStarted = true;
}

// ======================================================================
// Battery
// ======================================================================

void updateBattery(unsigned long now) {
#if BATTERY_ADC_PIN >= 0
  static unsigned long lastMs = 0;
  static uint8_t lowCount = 0, critCount = 0;
  if (now - lastMs < 1000) return;
  lastMs = now;
  float v = analogReadMilliVolts(BATTERY_ADC_PIN) / 1000.0f * BATTERY_DIVIDER;
  if (v < 1.0f) {  // nothing connected: running from USB
    batteryVolts = 0;
    batteryLow = batteryCritical = false;
    lowCount = critCount = 0;
    return;
  }
  batteryVolts = batteryVolts <= 0 ? v : batteryVolts * 0.8f + v * 0.2f;
  // Servo current makes the voltage dip briefly: require 5 low readings in a row.
  lowCount = batteryVolts < BATTERY_LOW_V ? (uint8_t)min(lowCount + 1, 10) : 0;
  critCount = batteryVolts < BATTERY_CUTOFF_V ? (uint8_t)min(critCount + 1, 10) : 0;
  bool wasLow = batteryLow;
  batteryLow = lowCount >= 5 || (batteryLow && batteryVolts < BATTERY_LOW_V + 0.2f);
  if (batteryLow && !wasLow) playReaction("lowbattery");
  bool wasCritical = batteryCritical;
  batteryCritical = critCount >= 5 || (batteryCritical && batteryVolts < BATTERY_CUTOFF_V + 0.3f);
  if (batteryCritical && !wasCritical) {
    Serial.println("Battery critical: resting.");
    runCommand("rest");
  }
#else
  (void)now;
#endif
}

// ======================================================================
// Setup & loop
// ======================================================================

void setup() {
  Serial.begin(115200);
  randomSeed(esp_random());

  prefs.begin("sesame", false);
  loadSettings();

  // I2C Init for ESP32
  Wire.begin(I2C_SDA, I2C_SCL);

  // OLED Init - the robot keeps working without its screen.
  displayOk = display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR);
  if (displayOk) {
    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);
    display.setCursor(0, 0);
    display.println(F("Setting up WiFi..."));
    display.display();
  } else {
    Serial.println(F("SSD1306 not found: continuing without the screen."));
  }

  // --- WIFI CONFIGURATION ---
  // Credentials are only stored when the user ticks "Remember this network".
  WiFi.persistent(false);
  setupApPassword();

  String bootSsid = "", bootPass = "";
  if (ENABLE_NETWORK_MODE && String(NETWORK_SSID).length() > 0) {
    bootSsid = NETWORK_SSID;
    bootPass = NETWORK_PASS;
  } else {
    bootSsid = prefs.getString("wssid", "");
    bootPass = prefs.getString("wpass", "");
  }
  if (bootSsid.length() > 0) {
    if (!connectToWifi(bootSsid, bootPass, 10000)) {
      Serial.println("Failed to connect to network. Running in AP-only mode.");
      WiFi.mode(WIFI_AP);  // Fall back to AP-only
    }
  } else {
    WiFi.mode(WIFI_AP);
    Serial.println("No home network configured. Running in AP-only mode.");
  }

  // --- ACCESS POINT CONFIGURATION ---
  WiFi.softAP(AP_SSID, apPassword.c_str());
  IPAddress myIP = WiFi.softAPIP();
  Serial.print("AP Created: " AP_SSID "  password: ");
  Serial.print(apPassword);
  Serial.print("  IP: ");
  Serial.println(myIP);

  // Build WiFi info text for scrolling + start mDNS responder
  if (networkConnected) {
    announceNetwork(bootSsid);
  } else {
    setApOnlyInfoText();
    startMdns();
  }
  setupOta();

  // Initialize input tracking
  lastInputTime = millis();
  firstInputReceived = false;
  showingWifiInfo = false;

  // Start DNS Server for Captive Portal (redirects every domain to the robot)
  dnsServer.start(DNS_PORT, "*", myIP);

  // Web Server Routes
  server.on("/", handleRoot);
  server.on("/cmd", handleCommandWeb);
  server.on("/getSettings", handleGetSettings);
  server.on("/setSettings", handleSetSettings);

  // JSON API
  server.on("/api/status", handleGetStatus);
  server.on("/api/command", handleApiCommand);
  server.on("/api/walk", handleWalk);
  server.on("/api/joints", handleJoints);
  server.on("/api/moves", handleMoves);
  server.on("/api/moves/delete", handleMoveDelete);
  server.on("/api/audio/tone", handleAudioTone);
  server.on("/api/audio/stop", handleAudioStop);
  server.on("/api/sounds", handleSounds);
  server.on("/api/sound", handleSoundPlay);
  server.on("/api/sounds/upload", HTTP_POST, handleClipUploadDone, handleClipUploadData);
  server.on("/api/sounds/delete", handleClipDelete);

  // WiFi provisioning endpoints (runtime network setup from the web UI)
  server.on("/api/wifi/scan", handleWifiScan);
  server.on("/api/wifi/connect", handleWifiConnect);
  server.on("/api/wifi/forget", handleWifiForget);
  server.on("/api/wifi/status", handleWifiStatus);

  // Catch-all route for captive portal (/api/* paths get a JSON 404)
  server.onNotFound(handleNotFound);
  server.begin();

  // Speaker (optional, board-config.h): sound arrives on AUDIO_PORT.
  if (SPEAKER_BCLK_PIN >= 0) {
    if (speakerBegin()) {
      speakerSetVolume(settings.volume);
      Serial.println("Speaker ready on port " + String(AUDIO_PORT));
    } else {
      Serial.println(F("Speaker: I2S could not start (check the pins in board-config.h)."));
    }
  }

  // Motion system. Servos are attached the first time a move uses them, so
  // the robot doesn't twitch at power-on.
  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2);
  ESP32PWM::allocateTimer(3);
  MotionCallbacks cb;
  cb.writeServo = writeServoHw;
  cb.setFace = cbSetFace;
  cb.enterIdle = cbEnterIdle;
  cb.relaxServos = relaxServosHw;
  motion.begin(cb);
  applySettings();

  customMoves.reserve(MAX_CUSTOM_MOVES);
  loadCustomMoves();
  playReaction("boot");  // the start-up chirp, or the saved "boot" clip

  // Show rest face on startup without moving motors
  setFace("rest");

  Serial.println(F("HTTP server & Captive Portal started. Type 'help' for serial commands."));
}

void loop() {
  unsigned long now = millis();
  dnsServer.processNextRequest();
  server.handleClient();
  if (otaStarted) ArduinoOTA.handle();
  updateWifiSetup();

  motion.update(now);
  runPendingLegacy();

  String act = activityName();
  if (act != currentCommand) currentCommand = act;

  updateAnimatedFace();
  updateIdleBlink();
  updateWifiInfoScroll();
  updateBattery(now);

  // A face set through the API goes back to the previous face after a while.
  if (faceHoldUntil != 0 && (long)(now - faceHoldUntil) >= 0) {
    faceHoldUntil = 0;
    if (!motion.busy()) {
      if (idleBeforeHold) enterIdle();
      else setFaceWithMode(faceBeforeHold, modeBeforeHold);
    }
  }

  handleSerial();
}

// ======================================================================
// Serial console (Arduino IDE Serial Monitor, 115200 baud). Type "help".
// ======================================================================

void printSerialHelp() {
  Serial.println(F("Commands:"));
  Serial.println(F("  rn wf / rn wb / rn tl / rn tr   walk forward/back, turn left/right"));
  Serial.println(F("  stop                            stop and stand"));
  Serial.println(F("  run <move>                      e.g. run dance (any built-in or custom move)"));
  Serial.println(F("  rn rs, rn st, rn wv, rn dn ...  short names for the tricks"));
  Serial.println(F("  face <name>                     show a face"));
  Serial.println(F("  <motor 0-7> <angle>             move one servo (no limits)"));
  Serial.println(F("  all <angle>                     move all servos"));
  Serial.println(F("  st                              show subtrim (calibration)"));
  Serial.println(F("  st <motor> <-90..90>            set subtrim"));
  Serial.println(F("  st save / st reset              save subtrim on the robot / reset to 0"));
  Serial.println(F("  batt                            battery voltage"));
  Serial.println(F("  beep / vol <0-100>              test the speaker / set and save its volume"));
  Serial.println(F("  sounds / sound <name>           list / play robot noises and saved clips"));
  Serial.println(F("  wifi                            Wi-Fi name, password and addresses"));
}

struct ShortCommand {
  const char* shortName;
  const char* command;
};

static const ShortCommand SHORT_COMMANDS[] = {
  {"rn wf", "forward"}, {"run walk", "forward"}, {"rn wb", "backward"}, {"rn tl", "left"},
  {"rn tr", "right"}, {"rn rs", "rest"}, {"run rest", "rest"}, {"rn st", "stand"},
  {"run stand", "stand"}, {"rn wv", "wave"}, {"rn dn", "dance"}, {"rn sw", "swim"},
  {"rn pt", "point"}, {"rn pu", "pushup"}, {"rn bw", "bow"}, {"rn ct", "cute"},
  {"rn fk", "freaky"}, {"rn wm", "worm"}, {"rn sk", "shake"}, {"rn sg", "shrug"},
  {"rn dd", "dead"}, {"rn cb", "crab"},
};

void manualServo(int motorNum, int angle) {
  int16_t angles[8] = {KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP};
  if (motorNum < 0) {
    for (int i = 0; i < 8; i++) angles[i] = angle;
  } else {
    angles[motorNum] = angle;
  }
  motion.puppet(angles, 0, false, millis());
}

void runSerialCommand(const char* buf) {
  int motorNum, angle;
  recordInput();
  for (size_t i = 0; i < sizeof(SHORT_COMMANDS) / sizeof(SHORT_COMMANDS[0]); i++) {
    if (strcmp(buf, SHORT_COMMANDS[i].shortName) == 0) {
      runCommandWithSound(SHORT_COMMANDS[i].command);
      return;
    }
  }
  if (strcmp(buf, "help") == 0 || strcmp(buf, "?") == 0) {
    printSerialHelp();
  } else if (strcmp(buf, "stop") == 0) {
    runCommand("stop");
  } else if (strncmp(buf, "run ", 4) == 0) {
    CmdResult r = runCommandWithSound(String(buf + 4));
    if (r == CMD_UNKNOWN) Serial.println("Unknown move. Type help.");
    else if (r == CMD_LOW_BATTERY) Serial.println("Battery too low.");
  } else if (strncmp(buf, "face ", 5) == 0 || strncmp(buf, "fc ", 3) == 0) {
    const char* faceName = (buf[1] == 'c') ? buf + 3 : buf + 5;
    if (faceExists(faceName)) {
      exitIdle();
      setFace(String(faceName));
      Serial.print("Face set to ");
      Serial.println(faceName);
    } else {
      Serial.println("Unknown face");
    }
  } else if (strcmp(buf, "subtrim") == 0 || strcmp(buf, "st") == 0) {
    Serial.println("Subtrim values:");
    for (int i = 0; i < 8; i++) {
      Serial.print("Motor "); Serial.print(i); Serial.print(" ("); Serial.print(SERVO_NAMES[i]); Serial.print("): ");
      if (settings.subtrim[i] >= 0) Serial.print("+");
      Serial.println(settings.subtrim[i]);
    }
  } else if (strcmp(buf, "subtrim save") == 0 || strcmp(buf, "st save") == 0) {
    saveSettings();
    Serial.println("Subtrim saved on the robot.");
  } else if (strcmp(buf, "subtrim reset") == 0 || strcmp(buf, "st reset") == 0) {
    for (int i = 0; i < 8; i++) settings.subtrim[i] = 0;
    Serial.println("All subtrim values reset to 0 (type 'st save' to keep this).");
  } else if (strncmp(buf, "subtrim ", 8) == 0 || strncmp(buf, "st ", 3) == 0) {
    const char* params = (buf[1] == 't') ? buf + 3 : buf + 8;
    int trimMotor, trimValue;
    if (sscanf(params, "%d %d", &trimMotor, &trimValue) == 2) {
      if (trimMotor < 0 || trimMotor >= 8) {
        Serial.println("Invalid motor number (0-7)");
      } else if (trimValue < -90 || trimValue > 90) {
        Serial.println("Subtrim value must be between -90 and +90");
      } else {
        settings.subtrim[trimMotor] = (int8_t)trimValue;
        if (servoAttached[trimMotor]) writeServoHw(trimMotor, motion.engine.position(trimMotor));
        Serial.print("Motor "); Serial.print(trimMotor); Serial.print(" subtrim set to ");
        if (trimValue >= 0) Serial.print("+");
        Serial.println(trimValue);
      }
    }
  } else if (strcmp(buf, "batt") == 0) {
    if (BATTERY_ADC_PIN < 0) Serial.println("Battery monitoring is off (see board-config.h).");
    else { Serial.print(batteryVolts, 2); Serial.println(" V"); }
  } else if (strcmp(buf, "beep") == 0) {
    if (!speakerEffect("beep")) Serial.println("No speaker (see board-config.h).");
  } else if (strcmp(buf, "sounds") == 0) {
    Serial.print("Robot noises:");
    for (uint8_t i = 0; i < SOUND_EFFECT_COUNT; i++) Serial.print(String(" ") + SOUND_EFFECTS[i].name);
    Serial.print("\nSaved clips:");
    int n = 0;
    forEachClip([&](const String& name, uint32_t) { Serial.print(" " + name); n++; });
    Serial.println(n ? "" : " none");
  } else if (strncmp(buf, "sound ", 6) == 0) {
    if (!speakerAvailable()) Serial.println("No speaker (see board-config.h).");
    else if (!playSound(String(buf + 6))) Serial.println("No such sound. Type sounds.");
  } else if (strncmp(buf, "vol ", 4) == 0) {
    if (sscanf(buf + 4, "%d", &angle) == 1 && angle >= 0 && angle <= 100) {
      settings.volume = (uint8_t)angle;
      applySettings();
      saveSettings();
      Serial.println("Volume " + String(angle));
    }
  } else if (strcmp(buf, "wifi") == 0) {
    Serial.println("Robot Wi-Fi: " AP_SSID "  password: " + apPassword + "  IP: " + WiFi.softAPIP().toString());
    if (networkConnected) Serial.println("Home network: " + WiFi.SSID() + "  IP: " + networkIP.toString());
  } else if (strncmp(buf, "all ", 4) == 0) {
    if (sscanf(buf + 4, "%d", &angle) == 1 && angle >= 0 && angle <= 180) {
      manualServo(-1, angle);
      Serial.print("All servos set to "); Serial.println(angle);
    }
  } else if (sscanf(buf, "%d %d", &motorNum, &angle) == 2) {
    if (motorNum >= 0 && motorNum < 8 && angle >= 0 && angle <= 180) {
      manualServo(motorNum, angle);
      Serial.print("Servo "); Serial.print(motorNum); Serial.print(" set to "); Serial.println(angle);
    } else {
      Serial.println("Motor 0-7, angle 0-180");
    }
  } else {
    Serial.println("Unknown command. Type help.");
  }
}

void handleSerial() {
  static char buf[48];
  static byte pos = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (pos > 0) {
        buf[pos] = '\0';
        runSerialCommand(buf);
        pos = 0;
      }
    } else if (pos < sizeof(buf) - 1) {
      buf[pos++] = c;
    }
  }
}

// ======================================================================
// Faces
// ======================================================================

void updateFaceBitmap(const unsigned char* bitmap) {
  if (!displayOk) return;
  display.clearDisplay();
  display.drawBitmap(0, 0, bitmap, 128, 64, SSD1306_WHITE);
  display.display();
}

uint8_t countFrames(const unsigned char* const* frames, uint8_t maxFrames) {
  if (frames == nullptr || frames[0] == nullptr) return 0;
  uint8_t count = 0;
  for (uint8_t i = 0; i < maxFrames; i++) {
    if (frames[i] == nullptr) break;
    count++;
  }
  return count;
}

void setFace(const String& faceName) {
  if (faceName == currentFaceName && currentFaceFrames != nullptr) return;

  currentFaceName = faceName;
  currentFaceFrameIndex = 0;
  lastFaceFrameMs = 0;
  faceFrameDirection = 1;
  faceAnimFinished = false;
  currentFaceFps = getFaceFpsForName(faceName);

  currentFaceFrames = face_defualt_frames;
  currentFaceFrameCount = countFrames(face_defualt_frames, MAX_FACE_FRAMES);

  for (size_t i = 0; i < (sizeof(faceEntries) / sizeof(faceEntries[0])); i++) {
    if (faceName.equalsIgnoreCase(faceEntries[i].name)) {
      currentFaceFrames = faceEntries[i].frames;
      currentFaceFrameCount = countFrames(faceEntries[i].frames, faceEntries[i].maxFrames);
      break;
    }
  }

  if (currentFaceFrameCount == 0) {
    currentFaceFrames = face_defualt_frames;
    currentFaceFrameCount = countFrames(face_defualt_frames, MAX_FACE_FRAMES);
    currentFaceName = "default";
    currentFaceFps = getFaceFpsForName(currentFaceName);
  }

  if (currentFaceFrameCount > 0 && currentFaceFrames[0] != nullptr) {
    updateFaceBitmap(currentFaceFrames[0]);
  }
}

void setFaceMode(FaceAnimMode mode) {
  currentFaceMode = mode;
  faceFrameDirection = 1;
  faceAnimFinished = false;
}

void setFaceWithMode(const String& faceName, FaceAnimMode mode) {
  setFaceMode(mode);
  setFace(faceName);
}

int getFaceFpsForName(const String& faceName) {
  for (size_t i = 0; i < (sizeof(faceFpsEntries) / sizeof(faceFpsEntries[0])); i++) {
    if (faceName.equalsIgnoreCase(faceFpsEntries[i].name)) {
      return faceFpsEntries[i].fps;
    }
  }
  return settings.faceFps;
}

void updateAnimatedFace() {
  if (currentFaceFrames == nullptr || currentFaceFrameCount <= 1) return;
  if (currentFaceMode == FACE_ANIM_ONCE && faceAnimFinished) return;

  unsigned long now = millis();
  int fps = max(1, (currentFaceFps > 0 ? currentFaceFps : (int)settings.faceFps));
  unsigned long interval = 1000UL / fps;
  if (now - lastFaceFrameMs >= interval) {
    lastFaceFrameMs = now;
    if (currentFaceMode == FACE_ANIM_LOOP) {
      currentFaceFrameIndex = (currentFaceFrameIndex + 1) % currentFaceFrameCount;
    } else if (currentFaceMode == FACE_ANIM_ONCE) {
      if (currentFaceFrameIndex + 1 >= currentFaceFrameCount) {
        currentFaceFrameIndex = currentFaceFrameCount - 1;
        faceAnimFinished = true;
      } else {
        currentFaceFrameIndex++;
      }
    } else {
      if (faceFrameDirection > 0) {
        if (currentFaceFrameIndex + 1 >= currentFaceFrameCount) {
          faceFrameDirection = -1;
          if (currentFaceFrameIndex > 0) currentFaceFrameIndex--;
        } else {
          currentFaceFrameIndex++;
        }
      } else {
        if (currentFaceFrameIndex == 0) {
          faceFrameDirection = 1;
          if (currentFaceFrameCount > 1) currentFaceFrameIndex++;
        } else {
          currentFaceFrameIndex--;
        }
      }
    }
    if (!showingWifiInfo) updateFaceBitmap(currentFaceFrames[currentFaceFrameIndex]);
  }
}

void scheduleNextIdleBlink(unsigned long minMs, unsigned long maxMs) {
  nextIdleBlinkMs = millis() + (unsigned long)random(minMs, maxMs);
}

void enterIdle() {
  idleActive = true;
  idleBlinkActive = false;
  idleBlinkRepeatsLeft = 0;
  setFaceWithMode("idle", FACE_ANIM_BOOMERANG);
  scheduleNextIdleBlink(3000, 7000);
}

void exitIdle() {
  idleActive = false;
  idleBlinkActive = false;
}

void updateIdleBlink() {
  if (!idleActive) return;

  if (!idleBlinkActive) {
    if ((long)(millis() - nextIdleBlinkMs) >= 0) {
      idleBlinkActive = true;
      if (idleBlinkRepeatsLeft == 0 && random(0, 100) < 30) {
        idleBlinkRepeatsLeft = 1; // double blink
      }
      setFaceWithMode("idle_blink", FACE_ANIM_ONCE);
    }
    return;
  }

  if (currentFaceMode == FACE_ANIM_ONCE && faceAnimFinished) {
    idleBlinkActive = false;
    setFaceWithMode("idle", FACE_ANIM_BOOMERANG);
    if (idleBlinkRepeatsLeft > 0) {
      idleBlinkRepeatsLeft--;
      scheduleNextIdleBlink(120, 220);
    } else {
      scheduleNextIdleBlink(3000, 7000);
    }
  }
}

void recordInput() {
  lastInputTime = millis();
  if (!firstInputReceived) {
    firstInputReceived = true;
    showingWifiInfo = false;
  }
}

void updateWifiInfoScroll() {
  if (!displayOk) return;
  // Don't show WiFi info if first input has been received
  if (firstInputReceived) {
    if (showingWifiInfo) {
      showingWifiInfo = false;
      // Restore the current face
      if (currentFaceFrames != nullptr && currentFaceFrameCount > 0) {
        updateFaceBitmap(currentFaceFrames[currentFaceFrameIndex]);
      }
    }
    return;
  }

  unsigned long now = millis();

  // Check if 30 seconds have passed without input
  if (!showingWifiInfo && (now - lastInputTime >= 30000)) {
    showingWifiInfo = true;
    wifiScrollPos = 0;
    lastWifiScrollMs = now;
  }

  if (!showingWifiInfo) return;

  // Update scroll every 150ms
  if (now - lastWifiScrollMs >= 150) {
    lastWifiScrollMs = now;

    display.clearDisplay();
    if (currentFaceFrames != nullptr && currentFaceFrameCount > 0) {
      display.drawBitmap(0, 0, currentFaceFrames[currentFaceFrameIndex], 128, 64, SSD1306_WHITE);
    }
    display.fillRect(0, 0, 128, 10, SSD1306_BLACK);
    display.setTextSize(1);
    display.setTextColor(SSD1306_WHITE);
    display.setTextWrap(false);
    display.setCursor(-wifiScrollPos, 1);
    display.print(wifiInfoText);
    display.setTextWrap(true);
    display.display();

    wifiScrollPos += 2;
    if (wifiScrollPos >= (int)(wifiInfoText.length() * 6)) {
      wifiScrollPos = 0;
    }
  }
}
