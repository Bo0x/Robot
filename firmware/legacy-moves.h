#pragma once
// Moves written the "old" way: code that calls setServoAngle() and
// delayWithFace(), such as moves exported from Sesame Studio.
//
// 1. Paste the function below.
// 2. Add it to LEGACY_MOVES with the command name that should start it.
// 3. Flash. The move then works from the web page, the API and the serial console.
//
// These helpers keep working as before, but now Stop interrupts them: once a
// stop or another command arrives, the remaining setServoAngle()/delayWithFace()
// calls return immediately and the robot moves on.
//
// Available helpers: setServoAngle(R1, 90), delayWithFace(300),
// setFaceWithMode("dance", FACE_ANIM_LOOP), setFace("happy"), runStandPose(1),
// pressingCheck("mymove", 300) (false once interrupted). Joints: R1 R2 L1 L2 R3 R4 L3 L4.
//
// Tip: the JSON format (POST /api/moves) needs no reflashing and can be saved
// on the robot. See firmware/README.md.

// Example:
// inline void runMyDance() {
//   setFaceWithMode("dance", FACE_ANIM_LOOP);
//   setServoAngle(R3, 120);
//   setServoAngle(L3, 60);
//   delayWithFace(300);
//   runStandPose(1);
// }

struct LegacyMove {
  const char* name;
  void (*run)();
};

static const LegacyMove LEGACY_MOVES[] = {
  // {"mydance", runMyDance},
  {nullptr, nullptr}  // keep this last
};
