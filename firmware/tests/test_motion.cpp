// Host tests for the motion system and JSON reader (no robot needed).
// Run: firmware/tests/run-host-tests.sh
#include <stdio.h>

#include <algorithm>
#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "../motion.h"
#include "../movement-sequences.h"

static int failures = 0;
static int checks = 0;
#define CHECK(cond)                                                   \
  do {                                                                \
    checks++;                                                         \
    if (!(cond)) {                                                    \
      failures++;                                                     \
      printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);        \
    }                                                                 \
  } while (0)

// ---------------------------------------------------------------------------
// Fake hardware
// ---------------------------------------------------------------------------
struct Write {
  unsigned long t;
  int ch;
  int angle;
};
static std::vector<Write> writes;
static std::vector<std::string> faces;
static int idleCalls = 0;
static int relaxCalls = 0;
static unsigned long clockMs = 0;

static void fakeWrite(uint8_t ch, int angle) { writes.push_back({clockMs, ch, angle}); }
static void fakeFace(const char* name, uint8_t) { faces.push_back(name); }
static void fakeIdle() { idleCalls++; }
static void fakeRelax() { relaxCalls++; }

static void reset(MotionController& m) {
  writes.clear();
  faces.clear();
  idleCalls = relaxCalls = 0;
  clockMs = 1000;
  MotionCallbacks cb;
  cb.writeServo = fakeWrite;
  cb.setFace = fakeFace;
  cb.enterIdle = fakeIdle;
  cb.relaxServos = fakeRelax;
  m = MotionController();
  m.begin(cb);
}

static void run(MotionController& m, unsigned long ms) {
  for (unsigned long i = 0; i < ms; i++) {
    m.update(clockMs);
    clockMs++;
  }
}

static void playBuiltin(MotionController& m, const char* name) {
  const BuiltinMove* b = findBuiltinMove(name);
  m.play(b->name, b->steps, b->count, m.trickSpeedDps, b->flags, clockMs);
}

// Writes grouped into phases (a gap of more than 50 ms starts a new phase).
typedef std::set<std::pair<int, int> > Phase;
static std::vector<Phase> phasesOf(const std::vector<Write>& w, std::vector<unsigned long>* starts = nullptr) {
  std::vector<Phase> out;
  unsigned long last = 0;
  for (size_t i = 0; i < w.size(); i++) {
    if (out.empty() || w[i].t - last > 50) {
      out.push_back(Phase());
      if (starts) starts->push_back(w[i].t);
    }
    out.back().insert(std::make_pair(w[i].ch, w[i].angle));
    last = w[i].t;
  }
  return out;
}

static Phase P(std::initializer_list<std::pair<int, int> > l) { return Phase(l); }

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

// The original runWalkPose(): lift, then 4 phases per cycle, each servo write
// followed by 20 ms, each phase followed by frameDelay (100 ms).
static void testGaitMatchesOriginalForwardWalk() {
  printf("gait reproduces the original forward walk\n");
  MotionController m;
  reset(m);
  m.walk(1, 0, 0, clockMs);
  run(m, 100 + 2 * 180 * 4 + 180);
  std::vector<unsigned long> starts;
  std::vector<Phase> ph = phasesOf(writes, &starts);
  CHECK(ph.size() >= 9);
  if (ph.size() < 9) return;
  CHECK(ph[0] == P({{R3, 143}, {L4, 148}}));
  for (int c = 0; c < 2; c++) {
    CHECK(ph[1 + 4 * c] == P({{R1, 170}, {L2, 106}, {L1, 78}, {R2, 18}}));
    CHECK(ph[2 + 4 * c] == P({{R3, 171}, {L4, 176}, {L3, 38}, {R4, 42}}));
    CHECK(ph[3 + 4 * c] == P({{L1, 10}, {R2, 76}, {R1, 102}, {L2, 164}}));
    CHECK(ph[4 + 4 * c] == P({{L3, 10}, {R4, 14}, {R3, 143}, {L4, 148}}));
  }
  // Timing: first lift after one frame, then 4 writes x 20 ms + 100 ms per phase.
  CHECK(starts[0] - 1000 == 100);
  CHECK(starts[1] - starts[0] == 2 * 20 + 100);
  for (size_t i = 2; i < 9; i++) CHECK(starts[i] - starts[i - 1] == 4 * 20 + 100);
  CHECK(std::string(m.activity()) == "forward");
}

static void checkHips(float speed, float turn, int r1a, int l2a, int l1a, int r2a, int r1b, int l2b, int l1b, int r2b) {
  float dr, dl;
  gaitMix(speed, turn, dr, dl);
  GaitTargets a, b;
  gaitPhaseTargets(0, dr, dl, a);
  gaitPhaseTargets(2, dr, dl, b);
  // The original turn tables differ by at most 4 degrees on a few joints.
  CHECK(abs(a.a[R1] - r1a) <= 4 && abs(a.a[L2] - l2a) <= 4 && abs(a.a[L1] - l1a) <= 4 && abs(a.a[R2] - r2a) <= 4);
  CHECK(abs(b.a[R1] - r1b) <= 4 && abs(b.a[L2] - l2b) <= 4 && abs(b.a[L1] - l1b) <= 4 && abs(b.a[R2] - r2b) <= 4);
}

static void testGaitMatchesOriginalTables() {
  printf("gait hips match the original backward / left / right tables\n");
  checkHips(-1, 0, 102, 164, 10, 76, 170, 106, 78, 18);  // runWalkBackward
  checkHips(0, 1, 166, 160, 12, 18, 102, 106, 78, 76);   // runTurnLeft
  checkHips(0, -1, 102, 106, 78, 76, 170, 164, 10, 18);  // runTurnRight
  float dr, dl;
  gaitMix(1, 0.5f, dr, dl);  // curve left: right side pushes harder
  CHECK(dr > dl && dr <= 1.0f && dl > 0);
  gaitMix(0.4f, 0, dr, dl);  // slow walk: smaller strides
  GaitTargets t;
  gaitPhaseTargets(0, dr, dl, t);
  CHECK(t.a[R1] > 136 && t.a[R1] < 170);
}

static void testWalkDurationStopsByItself() {
  printf("walking with a duration stops and stands by itself\n");
  MotionController m;
  reset(m);
  m.walk(1, 0, 1000, clockMs);
  run(m, 999);
  CHECK(std::string(m.activity()) == "forward");
  run(m, 2);
  CHECK(std::string(m.activity()) == "stand");
  run(m, 500);
  CHECK(!m.busy());
  CHECK(idleCalls == 1);
  for (uint8_t i = 0; i < NUM_SERVOS; i++) CHECK(m.engine.target(i) == STAND_STEPS[1].a[i]);
}

static void testStopInterruptsTrick() {
  printf("stop interrupts a trick immediately\n");
  MotionController m;
  reset(m);
  playBuiltin(m, "dance");
  run(m, 700);
  CHECK(std::string(m.activity()) == "dance");
  m.stop(clockMs);
  CHECK(std::string(m.activity()) == "stand");
  run(m, 300);
  CHECK(!m.busy());
  CHECK(m.engine.target(R4) == 0 && m.engine.target(L3) == 0);
  m.stop(clockMs);  // stopping when idle does nothing
  CHECK(!m.busy());
}

static void testWaveSequence() {
  printf("wave plays like the original (4 waves, then stand + idle)\n");
  MotionController m;
  reset(m);
  playBuiltin(m, "wave");
  run(m, 10000);
  CHECK(!m.busy());
  int waves = 0;
  for (size_t i = 0; i < writes.size(); i++) {
    if (writes[i].ch == L3 && writes[i].angle == 100) waves++;
  }
  CHECK(waves == 4);
  CHECK(!faces.empty() && faces.front() == "wave");
  CHECK(faces.back() == "stand");
  CHECK(idleCalls == 1);
  // The original takes about 3.7 s (8 + 4 + 1 + 8x1 + 8 servo writes of 20 ms,
  // plus 200 + 200 + 300 + 8x300 ms of waits). Unchanged joints are no longer
  // rewritten, so it is slightly quicker.
  unsigned long dur = writes.back().t - writes.front().t;
  printf("  wave took %lu ms\n", dur);
  CHECK(dur > 3300 && dur < 3800);
}

static void testAllBuiltinsFinish() {
  printf("every built-in trick finishes\n");
  for (uint8_t i = 0; i < BUILTIN_MOVE_COUNT; i++) {
    MotionController m;
    reset(m);
    playBuiltin(m, BUILTIN_MOVES[i].name);
    run(m, 20000);
    if (m.busy()) printf("  %s did not finish\n", BUILTIN_MOVES[i].name);
    CHECK(!m.busy());
  }
}

static void testRestRelaxesAndWakes() {
  printf("rest lets the servos go limp, the next move re-attaches them\n");
  MotionController m;
  reset(m);
  playBuiltin(m, "rest");
  run(m, 500);
  CHECK(relaxCalls == 1);
  writes.clear();
  playBuiltin(m, "dead");  // first step: stand
  run(m, 50);
  std::set<int> written;
  for (size_t i = 0; i < writes.size(); i++) written.insert(writes[i].ch);
  CHECK(written.size() >= 2);
  run(m, 2000);
  written.clear();
  for (size_t i = 0; i < writes.size(); i++) written.insert(writes[i].ch);
  CHECK(written.size() == 8);  // all servos re-attached
}

static void testUntouchedServosNeverWritten() {
  printf("servos are not driven until a move uses them\n");
  MotionController m;
  reset(m);
  int16_t a[8] = {KEEP, KEEP, KEEP, KEEP, KEEP, 120, KEEP, KEEP};
  m.puppet(a, 0, true, clockMs);
  run(m, 200);
  CHECK(writes.size() == 1 && writes[0].ch == R3 && writes[0].angle == 120);
}

static void testPuppetSmoothAndSafe() {
  printf("puppet mode moves smoothly and respects safety limits\n");
  MotionController m;
  reset(m);
  int16_t a[8] = {90, KEEP, KEEP, KEEP, KEEP, 90, KEEP, KEEP};
  m.puppet(a, 300, true, clockMs);
  run(m, 100);
  writes.clear();
  int16_t b[8] = {0, KEEP, KEEP, KEEP, KEEP, 180, KEEP, KEEP};  // R1 0 is unsafe -> 80
  m.puppet(b, 300, true, clockMs);
  run(m, 150);
  CHECK(m.engine.position(R3) > 120 && m.engine.position(R3) < 150);  // ~45 deg after 150 ms
  run(m, 400);
  CHECK(m.engine.position(R3) == 180);
  CHECK(m.engine.position(R1) == 80);
  CHECK(writes.size() > 20);  // many small steps, not one jump
}

static void testTrickSpeedSetting() {
  printf("the slow/medium speed setting smooths tricks\n");
  MotionController m;
  reset(m);
  m.trickSpeedDps = 180;
  playBuiltin(m, "stand");
  run(m, 3000);
  writes.clear();
  playBuiltin(m, "rest");  // feet travel 90 degrees -> about 0.5 s
  run(m, 200);
  CHECK(m.busy());
  run(m, 1000);
  CHECK(!m.busy());
  CHECK(writes.size() > 50);
}

static bool fakeFaceExists(const char* n) { return std::string(n) != "nope"; }
static bool fakeNameTaken(const char* n) { return isReservedMoveName(n); }

static bool parseMove(const char* json, CustomMove& out, std::string& err) {
  JsonValue root;
  if (!jsonParse(json, strlen(json), root, &err)) return false;
  return parseCustomMove(root, fakeFaceExists, fakeNameTaken, out, err);
}

static void testCustomMoves() {
  printf("custom moves: parsing, limits and errors\n");
  CustomMove mv;
  std::string err;
  CHECK(parseMove("{\"name\":\"happy_hop\",\"face\":\"excited\",\"steps\":["
                  "{\"R3\":120,\"L3\":60,\"wait\":300},"
                  "{\"repeat\":3,\"steps\":[{\"R1\":0,\"wait\":100},{\"R1\":170}]},"
                  "{\"face\":\"happy\",\"faceMode\":\"loop\",\"wait\":200}]}",
                  mv, err));
  CHECK(err.empty());
  CHECK(mv.name == "happy_hop");
  CHECK(mv.steps.front().kind == STEP_FACE);
  CHECK(mv.steps.back().kind == STEP_IDLE);  // ends with the standard stand-up
  bool clamped = false;
  for (size_t i = 0; i < mv.steps.size(); i++) {
    if (mv.steps[i].kind == STEP_JOINTS && mv.steps[i].a[R1] == 80) clamped = true;
  }
  CHECK(clamped);  // R1 0 -> 80 (safe range)

  MotionController m;
  reset(m);
  m.play(mv.name.c_str(), mv.steps.data(), (uint16_t)mv.steps.size(), 0, 0, clockMs);
  run(m, 5000);
  CHECK(!m.busy());
  int hops = 0;
  for (size_t i = 0; i < writes.size(); i++) {
    if (writes[i].ch == R1 && writes[i].angle == 80) hops++;
  }
  CHECK(hops == 3);

  CHECK(parseMove("{\"name\":\"stay_down\",\"end\":\"stay\",\"steps\":[{\"R4\":90}]}", mv, err));
  CHECK(mv.steps.back().kind == STEP_JOINTS);

  CHECK(!parseMove("{\"name\":\"dance\",\"steps\":[{\"R1\":90}]}", mv, err));  // built-in name
  CHECK(!parseMove("{\"name\":\"Bad Name\",\"steps\":[{\"R1\":90}]}", mv, err));
  CHECK(!parseMove("{\"name\":\"x\",\"steps\":[{\"R9\":90}]}", mv, err));
  CHECK(err.find("R9") != std::string::npos);
  CHECK(!parseMove("{\"name\":\"x\",\"steps\":[{\"face\":\"nope\"}]}", mv, err));
  CHECK(!parseMove("{\"name\":\"x\",\"steps\":[{\"wait\":9000}]}", mv, err));
  CHECK(!parseMove("{\"name\":\"x\",\"steps\":[]}", mv, err));
  CHECK(!parseMove("{\"name\":\"x\",\"steps\":[{\"repeat\":2,\"steps\":[{\"repeat\":2,\"steps\":[{\"repeat\":2,"
                   "\"steps\":[{\"repeat\":2,\"steps\":[{\"R1\":90}]}]}]}]}]}",
                   mv, err));  // nested 4 deep
  CHECK(!parseMove("{\"name\":\"x\",\"steps\":[{\"repeat\":20,\"steps\":[{\"repeat\":20,\"steps\":["
                   "{\"R1\":90,\"wait\":1000}]}]}]}",
                   mv, err));  // 400 s long
  CHECK(err.find("too long") != std::string::npos);
  CHECK(!parseMove("{\"name\":\"x\",\"evil\":1,\"steps\":[{\"R1\":90}]}", mv, err));
  CHECK(parseMove("{\"name\":\"desc\",\"description\":\"a little hop\",\"steps\":[{\"R1\":90}]}", mv, err));
  CHECK(mv.description == "a little hop");
  CHECK(!parseMove("{\"name\":\"desc\",\"description\":5,\"steps\":[{\"R1\":90}]}", mv, err));
}

static void testJson() {
  printf("JSON reader\n");
  JsonValue v;
  std::string err;
  const char* doc = "{\"a\": [1, -2.5e2, true, null, \"x\\\"\\u00e9\\ud83d\\ude00\"], \"b\": {\"c\": \"\"}}";
  CHECK(jsonParse(doc, strlen(doc), v, &err));
  CHECK(v.get("a")->items.size() == 5);
  CHECK(v.get("a")->items[1].n == -250);
  CHECK(v.get("a")->items[2].b);
  CHECK(v.get("a")->items[4].s == "x\"\xc3\xa9\xf0\x9f\x98\x80");
  CHECK(v.get("b")->get("c")->s.empty());
  CHECK(v.get("missing") == nullptr);
  const char* bad[] = {"", "{", "{\"a\":}", "[1,]", "{\"a\":1} x", "\"\x01\"", "nul", "{'a':1}", "[1 2]"};
  for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
    JsonValue x;
    CHECK(!jsonParse(bad[i], strlen(bad[i]), x, &err));
  }
  std::string deep(20, '[');
  deep += std::string(20, ']');
  CHECK(!jsonParse(deep.c_str(), deep.size(), v, &err));
  CHECK(jsonEscapeStd("a\"b\\c\n") == "a\\\"b\\\\c\\u000a");
}

int main() {
  testGaitMatchesOriginalForwardWalk();
  testGaitMatchesOriginalTables();
  testWalkDurationStopsByItself();
  testStopInterruptsTrick();
  testWaveSequence();
  testAllBuiltinsFinish();
  testRestRelaxesAndWakes();
  testUntouchedServosNeverWritten();
  testPuppetSmoothAndSafe();
  testTrickSpeedSetting();
  testCustomMoves();
  testJson();
  printf("\n%d checks, %d failed\n", checks, failures);
  return failures == 0 ? 0 : 1;
}
