#pragma once
// Sesame motion system: everything that decides where the legs go and when.
//
//   MotionEngine     - moves the 8 servos toward their targets without blocking:
//                      instantly but one servo at a time (limits current spikes,
//                      like the original firmware), or smoothly at N degrees/second.
//   Sequencer        - plays a move written as data (a list of Steps).
//   MotionController - the robot's "motor brain": tricks, the steerable walking
//                      gait, direct joint control ("puppet"), stop and safety limits.
//   parseCustomMove  - turns a JSON move (from the API or flash) into Steps.
//
// Plain C++11 with no Arduino dependencies, so it can be unit-tested on a PC
// (firmware/tests/). The .ino supplies the hardware through MotionCallbacks.

#include <math.h>
#include <stdint.h>
#include <string.h>
#include <string>
#include <vector>

#include "sesame-json.h"

// Servo channel order. Front legs: R1/L1 hips, R3/L3 feet. Back legs: R2/L2
// hips, R4/L4 feet (docs/build-guide/assets/sesame-angle-guide.png).
enum ServoName : uint8_t {
  R1 = 0,
  R2 = 1,
  L1 = 2,
  L2 = 3,
  R4 = 4,
  R3 = 5,
  L3 = 6,
  L4 = 7
};

static const uint8_t NUM_SERVOS = 8;
static const char* const SERVO_NAMES[NUM_SERVOS] = {"R1", "R2", "L1", "L2", "R4", "R3", "L3", "L4"};

inline int servoIndexFromName(const char* name) {
  for (uint8_t i = 0; i < NUM_SERVOS; i++) {
    if (strcmp(name, SERVO_NAMES[i]) == 0) return i;
  }
  return -1;
}

enum FaceAnimMode : uint8_t {
  FACE_ANIM_LOOP = 0,
  FACE_ANIM_ONCE = 1,
  FACE_ANIM_BOOMERANG = 2
};

// "Leave this joint where it is."
static const int16_t KEEP = -1;

// Safe ranges for moves that don't come from the built-in tricks (custom moves,
// the AI, "copy me"). Each hip stays in its own quarter so legs can't collide.
// Index order: R1, R2, L1, L2, R4, R3, L3, L4.
static const int16_t SAFE_MIN[NUM_SERVOS] = {80, 0, 0, 80, 0, 0, 0, 0};
static const int16_t SAFE_MAX[NUM_SERVOS] = {180, 100, 100, 180, 180, 180, 180, 180};

inline int clampInt(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }
inline int safeAngle(uint8_t ch, int angle) { return clampInt(angle, SAFE_MIN[ch], SAFE_MAX[ch]); }

// ---------------------------------------------------------------------------
// Steps: the building blocks of every move
// ---------------------------------------------------------------------------

enum StepKind : uint8_t {
  STEP_JOINTS,      // set joint targets (KEEP = unchanged), wait until reached, then hold `ms`
  STEP_WAIT,        // wait `ms`
  STEP_FACE,        // show face `face` with animation `mode`
  STEP_REPEAT,      // repeat the following steps up to the matching STEP_END_REPEAT `ms` times
  STEP_END_REPEAT,
  STEP_IDLE         // switch the face to the idle/blink animation
};

static const uint8_t FACE_NAME_LEN = 16;

struct Step {
  uint8_t kind;
  int16_t a[NUM_SERVOS];
  uint16_t ms;
  char face[FACE_NAME_LEN];
  uint8_t mode;
};

// Moves that end at "rest" may let the servos go limp to save the battery.
static const uint8_t MOVE_RELAX_AT_END = 1;

// The standard ending of a trick: stand up, then idle face.
static const Step STAND_STEPS[] = {
  {STEP_FACE, {KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP}, 0, "stand", FACE_ANIM_ONCE},
  {STEP_JOINTS, {135, 45, 45, 135, 0, 180, 0, 180}, 0, "", 0},
  {STEP_IDLE, {KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP}, 0, "", 0},
};
static const uint16_t STAND_STEP_COUNT = sizeof(STAND_STEPS) / sizeof(STAND_STEPS[0]);

struct MotionCallbacks {
  void (*writeServo)(uint8_t ch, int angle) = nullptr;   // must attach the servo if needed
  void (*setFace)(const char* name, uint8_t mode) = nullptr;
  void (*enterIdle)() = nullptr;
  void (*relaxServos)() = nullptr;                       // detach all servos (go limp)
};

// ---------------------------------------------------------------------------
// MotionEngine
// ---------------------------------------------------------------------------

class MotionEngine {
 public:
  float speedDps = 0;       // 0 = jump instantly (staggered); otherwise degrees per second
  uint16_t staggerMs = 20;  // gap between instant jumps of different servos

  void begin(void (*write)(uint8_t, int)) {
    write_ = write;
    for (uint8_t i = 0; i < NUM_SERVOS; i++) {
      pos_[i] = 90;
      tgt_[i] = 90;
      known_[i] = false;
      dirty_[i] = false;
      used_[i] = false;
    }
  }

  // A servo is only ever written once a move has given it a target.
  void setTarget(uint8_t ch, int angle) {
    if (ch >= NUM_SERVOS || angle == KEEP) return;
    tgt_[ch] = (int16_t)clampInt(angle, 0, 180);
    used_[ch] = true;
  }

  void setTargets(const int16_t a[NUM_SERVOS]) {
    for (uint8_t i = 0; i < NUM_SERVOS; i++) setTarget(i, a[i]);
  }

  int target(uint8_t ch) const { return tgt_[ch]; }
  int position(uint8_t ch) const { return (int)lroundf(pos_[ch]); }

  // Every commanded servo is at its target, and the last instant jump has had
  // its current-settling time (staggerMs), exactly like the original firmware.
  bool settled(unsigned long now) const {
    for (uint8_t i = 0; i < NUM_SERVOS; i++) {
      if (!used_[i]) continue;
      if (needsJump(i) || fabsf(pos_[i] - tgt_[i]) > 0.01f) return false;
    }
    return !jumped_ || (unsigned long)(now - lastJump_) >= staggerMs;
  }

  // Stop where we are (emergency stop).
  void freeze() {
    for (uint8_t i = 0; i < NUM_SERVOS; i++) {
      if (known_[i]) tgt_[i] = (int16_t)lroundf(pos_[i]);
    }
  }

  // Positions are no longer trusted (servos were detached): the next update
  // writes every commanded servo once, which also re-attaches it.
  void forget() {
    for (uint8_t i = 0; i < NUM_SERVOS; i++) dirty_[i] = used_[i];
  }

  void update(unsigned long now) {
    unsigned long dt = now - lastUpdate_;
    if (dt > 100) dt = 100;
    lastUpdate_ = now;

    // Instant jumps: one servo per staggerMs, or all at once if staggerMs == 0.
    for (uint8_t n = 0; n < NUM_SERVOS; n++) {
      if (jumped_ && staggerMs > 0 && (unsigned long)(now - lastJump_) < staggerMs) break;
      int ch = nextJump();
      if (ch < 0) break;
      pos_[ch] = tgt_[ch];
      known_[ch] = true;
      dirty_[ch] = false;
      write(ch);
      lastJump_ = now;
      jumped_ = true;
      if (staggerMs > 0) break;
    }

    // Smooth movement for servos whose position is known.
    if (speedDps > 0 && dt > 0) {
      float maxStep = speedDps * (float)dt / 1000.0f;
      for (uint8_t i = 0; i < NUM_SERVOS; i++) {
        if (!used_[i] || !known_[i] || dirty_[i]) continue;
        float diff = tgt_[i] - pos_[i];
        if (fabsf(diff) < 0.01f) continue;
        int before = (int)lroundf(pos_[i]);
        pos_[i] = fabsf(diff) <= maxStep ? tgt_[i] : pos_[i] + (diff > 0 ? maxStep : -maxStep);
        if ((int)lroundf(pos_[i]) != before) write(i);
      }
    }
  }

 private:
  void (*write_)(uint8_t, int) = nullptr;
  float pos_[NUM_SERVOS];
  int16_t tgt_[NUM_SERVOS];
  bool known_[NUM_SERVOS];   // pos_ reflects the real servo
  bool dirty_[NUM_SERVOS];   // must be rewritten (re-attached) even if at target
  bool used_[NUM_SERVOS];    // has been given a target at least once
  unsigned long lastJump_ = 0;
  unsigned long lastUpdate_ = 0;
  bool jumped_ = false;

  bool needsJump(uint8_t i) const {
    if (!used_[i]) return false;
    if (dirty_[i] || !known_[i]) return true;  // unknown position: can't interpolate
    return speedDps <= 0 && fabsf(pos_[i] - tgt_[i]) > 0.01f;
  }

  int nextJump() const {
    for (uint8_t i = 0; i < NUM_SERVOS; i++) {
      if (needsJump(i)) return i;
    }
    return -1;
  }

  void write(uint8_t ch) {
    if (write_) write_(ch, (int)lroundf(pos_[ch]));
  }
};

// ---------------------------------------------------------------------------
// Sequencer: plays a list of Steps
// ---------------------------------------------------------------------------

class Sequencer {
 public:
  void start(const Step* steps, uint16_t count) {
    steps_ = steps;
    count_ = count;
    idx_ = 0;
    depth_ = 0;
    phase_ = NEXT;
  }

  void cancel() { steps_ = nullptr; }
  bool running() const { return steps_ != nullptr; }

  // Returns true when the sequence has just finished.
  bool update(MotionEngine& eng, const MotionCallbacks& cb, unsigned long now) {
    if (!steps_) return false;
    for (int guard = 0; guard < 64; guard++) {
      if (phase_ == SETTLING) {
        if (!eng.settled(now)) return false;
        const Step& s = steps_[idx_];
        idx_++;
        if (s.ms > 0) {
          holdUntil_ = now + s.ms;
          phase_ = HOLDING;
        } else {
          phase_ = NEXT;
        }
        continue;
      }
      if (phase_ == HOLDING) {
        if ((long)(now - holdUntil_) < 0) return false;
        phase_ = NEXT;
        continue;
      }
      // NEXT
      if (idx_ >= count_) {
        steps_ = nullptr;
        return true;
      }
      const Step& s = steps_[idx_];
      switch (s.kind) {
        case STEP_JOINTS:
          for (uint8_t i = 0; i < NUM_SERVOS; i++) {
            if (s.a[i] != KEEP) {
              eng.setTarget(i, s.a[i]);
            }
          }
          phase_ = SETTLING;
          break;
        case STEP_WAIT:
          idx_++;
          holdUntil_ = now + s.ms;
          phase_ = HOLDING;
          break;
        case STEP_FACE:
          if (cb.setFace) cb.setFace(s.face, s.mode);
          idx_++;
          break;
        case STEP_IDLE:
          if (cb.enterIdle) cb.enterIdle();
          idx_++;
          break;
        case STEP_REPEAT:
          if (depth_ < MAX_DEPTH) {
            loops_[depth_].begin = idx_ + 1;
            loops_[depth_].remaining = s.ms > 0 ? s.ms - 1 : 0;
            depth_++;
          }
          idx_++;
          break;
        case STEP_END_REPEAT:
          if (depth_ > 0 && loops_[depth_ - 1].remaining > 0) {
            loops_[depth_ - 1].remaining--;
            idx_ = loops_[depth_ - 1].begin;
          } else {
            if (depth_ > 0) depth_--;
            idx_++;
          }
          break;
        default:
          idx_++;
          break;
      }
    }
    return false;
  }

 private:
  enum Phase : uint8_t { NEXT, SETTLING, HOLDING };
  static const uint8_t MAX_DEPTH = 4;
  struct Loop {
    uint16_t begin;
    uint16_t remaining;
  };
  const Step* steps_ = nullptr;
  uint16_t count_ = 0;
  uint16_t idx_ = 0;
  Phase phase_ = NEXT;
  unsigned long holdUntil_ = 0;
  Loop loops_[MAX_DEPTH];
  uint8_t depth_ = 0;
};

// ---------------------------------------------------------------------------
// Walking gait
// ---------------------------------------------------------------------------
// The original forward/backward/turn walks (remastered by @Sairous) share the
// same foot motion; only the hip swings differ. Each side's hips swing between
// two angles, and the direction of the swing decides where that side pushes.
// So the gait is driven by one number per side: +1 pushes forward, -1 backward,
// 0 marks time. speed/turn mix into those, which reproduces the original walks
// exactly at full speed and allows anything in between (gentle curves, slow walk).

struct GaitTargets {
  int16_t a[NUM_SERVOS];
};

inline void gaitPhaseTargets(int phase, float dRight, float dLeft, GaitTargets& out) {
  for (uint8_t i = 0; i < NUM_SERVOS; i++) out.a[i] = KEEP;
  // Hip centres and half-swings, derived from the original walk tables.
  const float r1c = 136, r1h = 34, r2c = 47, r2h = 29, l1c = 44, l1h = 34, l2c = 135, l2h = 29;
  switch (phase) {
    case -1:  // first lift before the cycle starts
      out.a[R3] = 143; out.a[L4] = 148;
      break;
    case 0:   // diagonal pair A swings while B pushes
      out.a[R1] = (int16_t)lroundf(r1c + r1h * dRight);
      out.a[L2] = (int16_t)lroundf(l2c - l2h * dLeft);
      out.a[L1] = (int16_t)lroundf(l1c + l1h * dLeft);
      out.a[R2] = (int16_t)lroundf(r2c - r2h * dRight);
      break;
    case 1:   // A lands, B lifts
      out.a[R3] = 171; out.a[L4] = 176; out.a[L3] = 38; out.a[R4] = 42;
      break;
    case 2:   // B swings while A pushes
      out.a[R1] = (int16_t)lroundf(r1c - r1h * dRight);
      out.a[L2] = (int16_t)lroundf(l2c + l2h * dLeft);
      out.a[L1] = (int16_t)lroundf(l1c - l1h * dLeft);
      out.a[R2] = (int16_t)lroundf(r2c + r2h * dRight);
      break;
    default:  // 3: B lands, A lifts
      out.a[L3] = 10; out.a[R4] = 14; out.a[R3] = 143; out.a[L4] = 148;
      break;
  }
}

// speed: -1 (backward) .. 1 (forward); turn: -1 (right) .. 1 (left).
inline void gaitMix(float speed, float turn, float& dRight, float& dLeft) {
  dRight = speed + turn;
  dLeft = speed - turn;
  float m = fabsf(dRight) > fabsf(dLeft) ? fabsf(dRight) : fabsf(dLeft);
  if (m > 1) {
    dRight /= m;
    dLeft /= m;
  }
}

// ---------------------------------------------------------------------------
// Custom moves (JSON)
// ---------------------------------------------------------------------------
// {
//   "name": "happy_hop",          lowercase letters, digits, _ and -, up to 24 chars
//   "face": "excited",            optional face at the start
//   "speed": 300,                 optional degrees/second, 0 = as fast as possible
//   "end": "stand",               "stand" (default) or "stay"
//   "steps": [
//     {"R3": 120, "L3": 60, "wait": 300},       joints by name, then wait ms
//     {"face": "happy", "faceMode": "loop"},
//     {"repeat": 3, "steps": [ ... ]}           repeat a block (nested up to 3 deep)
//   ]
// }
// Joint angles are clamped to the safe ranges above.

struct CustomMove {
  std::string name;
  std::string description;  // optional, shown to Sesame Brain
  std::vector<Step> steps;
  float speedDps = 0;
  uint8_t flags = 0;
};

static const uint16_t CUSTOM_MAX_STEPS = 160;
static const uint32_t CUSTOM_MAX_DURATION_MS = 120000;

inline bool validMoveName(const std::string& n) {
  if (n.empty() || n.size() > 24) return false;
  for (size_t i = 0; i < n.size(); i++) {
    char c = n[i];
    if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) return false;
  }
  return true;
}

inline Step blankStep(uint8_t kind) {
  Step s;
  s.kind = kind;
  for (uint8_t i = 0; i < NUM_SERVOS; i++) s.a[i] = KEEP;
  s.ms = 0;
  s.face[0] = '\0';
  s.mode = FACE_ANIM_ONCE;
  return s;
}

inline bool parseFaceMode(const JsonValue* v, uint8_t& mode, std::string& err) {
  if (!v) return true;
  if (!v->isStr()) { err = "faceMode must be loop, once or boomerang"; return false; }
  if (v->s == "loop") mode = FACE_ANIM_LOOP;
  else if (v->s == "once") mode = FACE_ANIM_ONCE;
  else if (v->s == "boomerang") mode = FACE_ANIM_BOOMERANG;
  else { err = "faceMode must be loop, once or boomerang"; return false; }
  return true;
}

inline bool addFaceStep(const JsonValue* face, const JsonValue* mode, bool (*faceExists)(const char*),
                        std::vector<Step>& out, std::string& err) {
  if (!face) return true;
  if (!face->isStr() || face->s.size() >= FACE_NAME_LEN || (faceExists && !faceExists(face->s.c_str()))) {
    err = "unknown face";
    return false;
  }
  Step s = blankStep(STEP_FACE);
  strncpy(s.face, face->s.c_str(), FACE_NAME_LEN - 1);
  s.face[FACE_NAME_LEN - 1] = '\0';
  if (!parseFaceMode(mode, s.mode, err)) return false;
  out.push_back(s);
  return true;
}

inline bool parseStepList(const JsonValue& list, int depth, bool (*faceExists)(const char*),
                          std::vector<Step>& out, uint32_t& durationMs, std::string& err) {
  if (!list.isArr() || list.items.empty()) { err = "steps must be a non-empty list"; return false; }
  for (size_t i = 0; i < list.items.size(); i++) {
    const JsonValue& item = list.items[i];
    if (!item.isObj()) { err = "each step must be an object"; return false; }

    const JsonValue* rep = item.get("repeat");
    if (rep) {
      if (depth >= 3) { err = "repeat nested too deeply"; return false; }
      if (!rep->isNum() || rep->n < 1 || rep->n > 20) { err = "repeat must be 1 to 20"; return false; }
      const JsonValue* inner = item.get("steps");
      if (!inner || item.keys.size() != 2) { err = "a repeat step needs only repeat and steps"; return false; }
      Step begin = blankStep(STEP_REPEAT);
      begin.ms = (uint16_t)rep->n;
      out.push_back(begin);
      uint32_t innerMs = 0;
      if (!parseStepList(*inner, depth + 1, faceExists, out, innerMs, err)) return false;
      out.push_back(blankStep(STEP_END_REPEAT));
      durationMs += innerMs * (uint32_t)rep->n;
    } else {
      Step joints = blankStep(STEP_JOINTS);
      bool hasJoints = false;
      uint32_t wait = 0;
      for (size_t k = 0; k < item.keys.size(); k++) {
        const std::string& key = item.keys[k];
        const JsonValue& v = item.items[k];
        int ch = servoIndexFromName(key.c_str());
        if (ch >= 0) {
          if (!v.isNum()) { err = "joint angles must be numbers"; return false; }
          joints.a[ch] = (int16_t)safeAngle((uint8_t)ch, (int)lround(v.n));
          hasJoints = true;
        } else if (key == "wait") {
          if (!v.isNum() || v.n < 0 || v.n > 5000) { err = "wait must be 0 to 5000 ms"; return false; }
          wait = (uint32_t)v.n;
        } else if (key != "face" && key != "faceMode") {
          err = "unknown key in step: " + key;
          return false;
        }
      }
      if (!addFaceStep(item.get("face"), item.get("faceMode"), faceExists, out, err)) return false;
      if (hasJoints) {
        joints.ms = (uint16_t)wait;
        out.push_back(joints);
        durationMs += 100 + wait;
      } else if (wait > 0) {
        Step w = blankStep(STEP_WAIT);
        w.ms = (uint16_t)wait;
        out.push_back(w);
        durationMs += wait;
      }
    }
    if (out.size() > CUSTOM_MAX_STEPS) { err = "move has too many steps"; return false; }
  }
  return true;
}

inline bool parseCustomMove(const JsonValue& root, bool (*faceExists)(const char*),
                            bool (*nameTaken)(const char*), CustomMove& out, std::string& err) {
  if (!root.isObj()) { err = "move must be a JSON object"; return false; }
  const JsonValue* name = root.get("name");
  if (!name || !name->isStr() || !validMoveName(name->s)) {
    err = "name must be 1-24 lowercase letters, digits, _ or -";
    return false;
  }
  if (nameTaken && nameTaken(name->s.c_str())) { err = "that name is a built-in move"; return false; }
  for (size_t k = 0; k < root.keys.size(); k++) {
    const std::string& key = root.keys[k];
    if (key != "name" && key != "face" && key != "faceMode" && key != "speed" && key != "end" &&
        key != "steps" && key != "description") {
      err = "unknown key in move: " + key;
      return false;
    }
  }
  CustomMove move;
  move.name = name->s;
  const JsonValue* desc = root.get("description");
  if (desc) {
    if (!desc->isStr() || desc->s.size() > 120) { err = "description must be text, 120 characters at most"; return false; }
    move.description = desc->s;
  }
  const JsonValue* speed = root.get("speed");
  if (speed) {
    if (!speed->isNum() || speed->n < 0 || speed->n > 1000) { err = "speed must be 0 to 1000"; return false; }
    move.speedDps = (float)speed->n;
  }
  if (!addFaceStep(root.get("face"), root.get("faceMode"), faceExists, move.steps, err)) return false;
  const JsonValue* steps = root.get("steps");
  if (!steps) { err = "steps missing"; return false; }
  uint32_t durationMs = 0;
  if (!parseStepList(*steps, 0, faceExists, move.steps, durationMs, err)) return false;
  if (durationMs > CUSTOM_MAX_DURATION_MS) { err = "move is too long (max 2 minutes)"; return false; }

  const JsonValue* end = root.get("end");
  bool endStand = true;
  if (end) {
    if (!end->isStr() || (end->s != "stand" && end->s != "stay")) { err = "end must be stand or stay"; return false; }
    endStand = end->s == "stand";
  }
  if (endStand) {
    for (uint16_t i = 0; i < STAND_STEP_COUNT; i++) move.steps.push_back(STAND_STEPS[i]);
  }
  out = move;
  return true;
}

// ---------------------------------------------------------------------------
// MotionController
// ---------------------------------------------------------------------------

class MotionController {
 public:
  MotionEngine engine;
  uint16_t frameDelay = 100;     // pause between gait phases (ms)
  float trickSpeedDps = 0;       // 0 = original snappy moves
  float puppetSpeedDps = 300;

  void begin(const MotionCallbacks& cb) {
    cb_ = cb;
    engine.begin(cb.writeServo);
  }

  const char* activity() const { return activity_; }
  bool busy() const { return mode_ != IDLE; }
  bool walking() const { return mode_ == WALK; }

  void play(const char* name, const Step* steps, uint16_t count, float speedDps, uint8_t flags,
            unsigned long now) {
    wake();
    mode_ = SEQUENCE;
    flags_ = flags;
    engine.speedDps = speedDps;
    seq_.start(steps, count);
    setActivity(name);
    (void)now;
  }

  // speed: -1..1 (negative = backward), turn: -1..1 (positive = left).
  void walk(float speed, float turn, uint32_t durationMs, unsigned long now) {
    speed = clampF(speed, -1, 1);
    turn = clampF(turn, -1, 1);
    if (fabsf(speed) < 0.05f && fabsf(turn) < 0.05f) {
      stop(now);
      return;
    }
    gaitMix(speed, turn, dRight_, dLeft_);
    walkUntil_ = durationMs > 0 ? now + durationMs : 0;
    if (mode_ != WALK) {
      wake();
      seq_.cancel();
      mode_ = WALK;
      engine.speedDps = 0;
      gaitPhase_ = -1;
      gaitState_ = G_START;
      holdUntil_ = now + frameDelay;
      if (cb_.setFace) cb_.setFace("walk", FACE_ANIM_LOOP);
    }
    if (fabsf(turn) < 0.05f) setActivity(speed > 0 ? "forward" : "backward");
    else if (fabsf(speed) < 0.05f) setActivity(turn > 0 ? "left" : "right");
    else setActivity("walk");
  }

  // Joints straight from the API / "copy me". KEEP leaves a joint alone.
  void puppet(const int16_t angles[NUM_SERVOS], float speedDps, bool applySafeLimits, unsigned long now) {
    if (mode_ != PUPPET) {
      wake();
      seq_.cancel();
      mode_ = PUPPET;
      setActivity("puppet");
    }
    engine.speedDps = speedDps;
    for (uint8_t i = 0; i < NUM_SERVOS; i++) {
      if (angles[i] == KEEP) continue;
      engine.setTarget(i, applySafeLimits ? safeAngle(i, angles[i]) : angles[i]);
    }
    (void)now;
  }

  // Stop whatever is happening and stand up (does nothing when already idle).
  void stop(unsigned long now) {
    if (mode_ == IDLE) return;
    if (mode_ == SEQUENCE && strcmp(activity_, "stand") == 0) return;
    play("stand", STAND_STEPS, STAND_STEP_COUNT, 0, 0, now);
  }

  // Emergency stop: freeze in place, no stand-up.
  void halt() {
    seq_.cancel();
    engine.freeze();
    mode_ = IDLE;
    setActivity("");
  }

  void relax() {
    halt();
    if (cb_.relaxServos) cb_.relaxServos();
    relaxed_ = true;
    engine.forget();
  }

  void update(unsigned long now) {
    switch (mode_) {
      case SEQUENCE:
        if (seq_.update(engine, cb_, now)) {
          mode_ = IDLE;
          setActivity("");
          if (flags_ & MOVE_RELAX_AT_END) relaxAfterSettle_ = true;
        }
        break;
      case WALK:
        updateGait(now);
        break;
      default:
        break;
    }
    engine.update(now);
    if (relaxAfterSettle_ && mode_ == IDLE && engine.settled(now)) {
      relaxAfterSettle_ = false;
      if (relaxAtRest) relax();
    }
  }

  bool relaxAtRest = true;

 private:
  enum Mode : uint8_t { IDLE, SEQUENCE, WALK, PUPPET };
  enum GaitState : uint8_t { G_START, G_SETTLING, G_HOLDING };

  MotionCallbacks cb_;
  Sequencer seq_;
  Mode mode_ = IDLE;
  uint8_t flags_ = 0;
  char activity_[28] = "";
  bool relaxed_ = false;
  bool relaxAfterSettle_ = false;

  float dRight_ = 0, dLeft_ = 0;
  int gaitPhase_ = -1;
  GaitState gaitState_ = G_START;
  unsigned long holdUntil_ = 0;
  unsigned long walkUntil_ = 0;

  static float clampF(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }

  void setActivity(const char* name) {
    strncpy(activity_, name, sizeof(activity_) - 1);
    activity_[sizeof(activity_) - 1] = '\0';
  }

  void wake() {
    relaxAfterSettle_ = false;
    if (relaxed_) {
      relaxed_ = false;
      engine.forget();  // re-attach every servo at its current target
    }
  }

  void updateGait(unsigned long now) {
    if (walkUntil_ != 0 && (long)(now - walkUntil_) >= 0) {
      walkUntil_ = 0;
      stop(now);
      return;
    }
    switch (gaitState_) {
      case G_START:  // the original waits one frame before the first lift
        if ((long)(now - holdUntil_) < 0) return;
        applyPhase(gaitPhase_);
        gaitState_ = G_SETTLING;
        return;
      case G_SETTLING:
        if (!engine.settled(now)) return;
        holdUntil_ = now + frameDelay;
        gaitState_ = G_HOLDING;
        return;
      case G_HOLDING:
        if ((long)(now - holdUntil_) < 0) return;
        gaitPhase_ = (gaitPhase_ + 1) % 4;
        applyPhase(gaitPhase_);
        gaitState_ = G_SETTLING;
        return;
    }
  }

  void applyPhase(int phase) {
    GaitTargets t;
    gaitPhaseTargets(phase, dRight_, dLeft_, t);
    for (uint8_t i = 0; i < NUM_SERVOS; i++) {
      if (t.a[i] != KEEP) {
          engine.setTarget(i, t.a[i]);
      }
    }
  }
};
