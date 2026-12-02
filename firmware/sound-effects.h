#pragma once
// Robot noises the robot makes by itself (no PC needed): little chirps and
// beeps made of notes and slides, and which one goes with each move.
//
// Saved voice clips win: if a clip with the same name as a move is saved on
// the robot (e.g. "wave", recorded by Sesame Brain with /clips), the robot
// plays that instead of the chirp. See speaker.h.
//
// Plain C++, unit tested on a PC (tests/test_audio.cpp).

#include "audio.h"

struct SoundEffect {
  const char* name;
  const ToneNote* notes;
  uint8_t count;
};

// {Hz, ms} is a note, {0, ms} a pause, {Hz, ms, toHz} a slide from Hz to toHz.
static const ToneNote FX_BOOT[] = {{880, 70}, {0, 30}, {1320, 70}, {0, 30}, {1760, 120}};
static const ToneNote FX_HELLO[] = {{700, 90, 1400}, {0, 40}, {1000, 70}, {0, 30}, {1400, 140, 1800}};
static const ToneNote FX_HAPPY[] = {{1047, 90}, {1319, 90}, {1568, 90}, {2093, 200}};
static const ToneNote FX_SAD[] = {{700, 260, 520}, {0, 70}, {520, 450, 300}};
static const ToneNote FX_SURPRISED[] = {{400, 180, 1900}, {0, 40}, {1900, 90}};
static const ToneNote FX_YES[] = {{880, 80}, {0, 40}, {1320, 150}};
static const ToneNote FX_NO[] = {{520, 160}, {0, 60}, {360, 280}};
static const ToneNote FX_UHOH[] = {{900, 170}, {0, 60}, {620, 280, 560}};
static const ToneNote FX_EXCITED[] = {{800, 50, 1600}, {1600, 50, 800}, {800, 50, 1600}, {1600, 50, 800},
                                      {1000, 70, 2200}, {2200, 140}};
static const ToneNote FX_SLEEPY[] = {{600, 420, 320}, {0, 200}, {460, 520, 260}};
static const ToneNote FX_GIGGLE[] = {{1400, 60, 1800}, {0, 45}, {1300, 60, 1700}, {0, 45},
                                     {1200, 60, 1600}, {0, 45}, {1100, 100, 1500}};
static const ToneNote FX_TADA[] = {{784, 100}, {0, 30}, {784, 100}, {1047, 380}};
static const ToneNote FX_QUESTION[] = {{620, 120}, {0, 40}, {700, 220, 1350}};
static const ToneNote FX_LOVE[] = {{660, 160, 880}, {0, 60}, {880, 320, 1320}};
static const ToneNote FX_BOING[] = {{300, 120, 950}, {950, 230, 260}};
static const ToneNote FX_ROBOT[] = {{1800, 60, 900}, {1200, 60, 2000}, {600, 90, 1600}, {0, 40},
                                    {2000, 50}, {1500, 50}, {1800, 110, 1000}};
static const ToneNote FX_BEEP[] = {{660, 120}, {0, 40}, {990, 180}};

#define FX_ENTRY(name, table) {name, table, (uint8_t)(sizeof(table) / sizeof(table[0]))}
static const SoundEffect SOUND_EFFECTS[] = {
  FX_ENTRY("hello", FX_HELLO),     FX_ENTRY("happy", FX_HAPPY),   FX_ENTRY("excited", FX_EXCITED),
  FX_ENTRY("giggle", FX_GIGGLE),   FX_ENTRY("love", FX_LOVE),     FX_ENTRY("tada", FX_TADA),
  FX_ENTRY("yes", FX_YES),         FX_ENTRY("no", FX_NO),         FX_ENTRY("question", FX_QUESTION),
  FX_ENTRY("surprised", FX_SURPRISED), FX_ENTRY("uhoh", FX_UHOH), FX_ENTRY("sad", FX_SAD),
  FX_ENTRY("sleepy", FX_SLEEPY),   FX_ENTRY("boing", FX_BOING),   FX_ENTRY("robot", FX_ROBOT),
  FX_ENTRY("beep", FX_BEEP),       FX_ENTRY("boot", FX_BOOT),
};
#undef FX_ENTRY
static const uint8_t SOUND_EFFECT_COUNT = sizeof(SOUND_EFFECTS) / sizeof(SOUND_EFFECTS[0]);

inline const SoundEffect* findSoundEffect(const char* name) {
  for (uint8_t i = 0; i < SOUND_EFFECT_COUNT; i++) {
    if (strcmp(SOUND_EFFECTS[i].name, name) == 0) return &SOUND_EFFECTS[i];
  }
  return nullptr;
}

// Which noise goes with a move or event. nullptr = none (walking would beep
// at every press).
struct SoundReaction {
  const char* event;
  const char* effect;
};
static const SoundReaction SOUND_REACTIONS[] = {
  {"boot", "boot"},     {"rest", "sleepy"},    {"stand", "yes"},      {"wave", "hello"},
  {"dance", "excited"}, {"swim", "giggle"},    {"point", "surprised"}, {"pushup", "boing"},
  {"bow", "tada"},      {"cute", "love"},      {"freaky", "robot"},   {"worm", "giggle"},
  {"shake", "hello"},   {"shrug", "question"}, {"dead", "sad"},       {"crab", "robot"},
  {"lowbattery", "uhoh"},
};

inline const char* reactionEffect(const char* event) {
  for (size_t i = 0; i < sizeof(SOUND_REACTIONS) / sizeof(SOUND_REACTIONS[0]); i++) {
    if (strcmp(SOUND_REACTIONS[i].event, event) == 0) return SOUND_REACTIONS[i].effect;
  }
  return nullptr;
}

// Saved clips: /sounds/<name>.wav on the robot.
static const size_t CLIP_NAME_MAX = 24;
static const uint8_t MAX_CLIPS = 40;
static const uint32_t MAX_CLIP_BYTES = 512 * 1024;

// Lowercase letters, digits, - and _ (the name becomes a file name).
inline bool validClipName(const char* name) {
  size_t n = strlen(name);
  if (n == 0 || n > CLIP_NAME_MAX) return false;
  for (size_t i = 0; i < n; i++) {
    char c = name[i];
    if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '_')) return false;
  }
  return true;
}
