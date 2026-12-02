// Unit tests for audio.h (speaker sound processing). Built and run by
// tests/run-host-tests.sh with g++ on a PC.

#include <stdio.h>
#include <stdlib.h>
#include <vector>

#include "../audio.h"
#include "../sound-effects.h"
#include "../movement-sequences.h"

static int failures = 0, checks = 0;
#define CHECK(cond)                                                     \
  do {                                                                  \
    checks++;                                                           \
    if (!(cond)) {                                                      \
      failures++;                                                       \
      printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);          \
    }                                                                   \
  } while (0)

struct MemReader {
  std::vector<uint8_t> data;
  size_t pos = 0;
  bool read(uint8_t* buf, size_t n) {
    if (pos + n > data.size()) return false;
    memcpy(buf, &data[pos], n);
    pos += n;
    return true;
  }
  bool skip(size_t n) {
    if (pos + n > data.size()) return false;
    pos += n;
    return true;
  }
};

static void put16(std::vector<uint8_t>& v, uint16_t x) { v.push_back(x & 0xFF); v.push_back(x >> 8); }
static void put32(std::vector<uint8_t>& v, uint32_t x) { for (int i = 0; i < 4; i++) v.push_back((x >> (8 * i)) & 0xFF); }
static void putTag(std::vector<uint8_t>& v, const char* t) { v.insert(v.end(), t, t + 4); }

static std::vector<uint8_t> makeWav(uint16_t format, uint16_t channels, uint32_t rate, uint16_t bits,
                                    const std::vector<int16_t>& samples, bool extraChunk) {
  std::vector<uint8_t> v;
  putTag(v, "RIFF"); put32(v, 0); putTag(v, "WAVE");
  if (extraChunk) { putTag(v, "LIST"); put32(v, 5); v.insert(v.end(), 5, 'x'); v.push_back(0); }  // odd size + pad
  putTag(v, "fmt "); put32(v, 16);
  put16(v, format); put16(v, channels); put32(v, rate); put32(v, rate * channels * bits / 8);
  put16(v, channels * bits / 8); put16(v, bits);
  putTag(v, "data"); put32(v, (uint32_t)samples.size() * 2);
  for (int16_t s : samples) put16(v, (uint16_t)s);
  return v;
}

static void testWavHeader() {
  printf("WAV headers\n");
  WavFormat fmt;
  std::string err;
  MemReader r;
  r.data = makeWav(1, 1, 22050, 16, {1, 2, 3}, true);
  CHECK(readWavHeader(r, fmt, err));
  CHECK(fmt.channels == 1 && fmt.sampleRate == 22050 && fmt.bitsPerSample == 16 && fmt.dataBytes == 6);
  CHECK(r.data.size() - r.pos == 6);  // positioned at the samples

  struct Bad { uint16_t format, channels; uint32_t rate; uint16_t bits; const char* why; };
  const Bad bad[] = {{3, 1, 16000, 32, "float"}, {1, 1, 16000, 8, "8-bit"}, {1, 6, 16000, 16, "6 channels"},
                     {1, 1, 4000, 16, "too slow"}, {1, 1, 96000, 16, "too fast"}};
  for (const Bad& b : bad) {
    MemReader rb;
    rb.data = makeWav(b.format, b.channels, b.rate, b.bits, {0}, false);
    CHECK(!readWavHeader(rb, fmt, err));
  }
  MemReader junk;
  junk.data = {'h', 'e', 'l', 'l', 'o', ' ', 'w', 'o', 'r', 'l', 'd', '!', 0, 0};
  CHECK(!readWavHeader(junk, fmt, err));
  CHECK(err == "not a WAV file");
  MemReader cut;
  cut.data = makeWav(1, 1, 16000, 16, {0}, false);
  cut.data.resize(30);
  CHECK(!readWavHeader(cut, fmt, err));
}

static void testConverter() {
  printf("PCM to stereo frames, volume, split reads\n");
  std::vector<uint8_t> bytes;
  const int16_t mono[] = {1000, -1000, 32767, -32768, 0};
  for (int16_t s : mono) put16(bytes, (uint16_t)s);
  PcmConverter c;
  c.begin(1, 100);
  int16_t out[64];
  // Feed one byte at a time: samples split across reads must still come out right.
  std::vector<int16_t> got;
  for (size_t i = 0; i < bytes.size(); i++) {
    size_t used = 0;
    size_t frames = c.convert(&bytes[i], 1, out, 32, used);
    CHECK(used == 1);
    for (size_t f = 0; f < frames; f++) {
      CHECK(out[2 * f] == out[2 * f + 1]);  // same on both sides
      got.push_back(out[2 * f]);
    }
  }
  CHECK(got.size() == 5);
  CHECK(got[0] == 1000 && got[1] == -1000 && got[2] == 32767 && got[3] == -32768 && got[4] == 0);

  // Stereo input is mixed to mono; half volume is about a quarter of the level.
  std::vector<uint8_t> st;
  put16(st, 2000); put16(st, (uint16_t)(int16_t)-1000);
  c.begin(2, 50);
  size_t used = 0;
  CHECK(c.convert(st.data(), st.size(), out, 32, used) == 1);
  CHECK(out[0] == 500 * 64 / 256);
  c.setVolume(0);
  CHECK(c.convert(st.data(), st.size(), out, 32, used) == 1 && out[0] == 0);

  // Output space limits how much is read.
  c.begin(1, 100);
  std::vector<uint8_t> many(200, 0);
  CHECK(c.convert(many.data(), many.size(), out, 10, used) == 10);
  CHECK(used == 20);
}

static void testTones() {
  printf("beeps\n");
  const uint32_t rate = 16000;
  const uint32_t total = 1600;  // 100 ms
  std::vector<int16_t> buf(total * 2);
  for (uint32_t pos = 0; pos < total; pos += 256) {
    size_t n = total - pos < 256 ? total - pos : 256;
    fillTone(1000, 0, rate, pos, total, n, &buf[pos * 2], 100);
  }
  CHECK(buf[0] == 0);                        // fades in: no click
  CHECK(abs(buf[(total / 2) * 2]) == 9000);  // full level in the middle
  int crossings = 0;
  for (uint32_t i = 1; i < total; i++) {
    if ((buf[2 * i] > 0) != (buf[2 * (i - 1)] > 0) && buf[2 * i] != 0 && buf[2 * (i - 1)] != 0) crossings++;
  }
  CHECK(crossings >= 190 && crossings <= 201);  // 1000 Hz for 0.1 s: ~200 sign changes
  fillTone(0, 0, rate, 0, total, 256, &buf[0], 100);
  bool silent = true;
  for (int i = 0; i < 512; i++) silent = silent && buf[i] == 0;
  CHECK(silent);
  fillTone(1000, 0, rate, 0, total, 256, &buf[0], 0);
  CHECK(buf[400] == 0);  // volume 0
}

// Sign changes of a tone between two frames.
static int countCrossings(const std::vector<int16_t>& buf, uint32_t from, uint32_t to) {
  int crossings = 0;
  for (uint32_t i = from + 1; i < to; i++) {
    if ((buf[2 * i] > 0) != (buf[2 * (i - 1)] > 0) && buf[2 * i] != 0 && buf[2 * (i - 1)] != 0) crossings++;
  }
  return crossings;
}

static void testSlides() {
  printf("slides (robot noises)\n");
  const uint32_t rate = 16000;
  const uint32_t total = 16000;  // 1 s from 500 Hz up to 1500 Hz
  std::vector<int16_t> buf(total * 2);
  for (uint32_t pos = 0; pos < total; pos += 256) {
    size_t n = total - pos < 256 ? total - pos : 256;
    fillTone(500, 1500, rate, pos, total, n, &buf[pos * 2], 100);
  }
  // 0.1 s at the start is ~500-600 Hz, at the end ~1400-1500 Hz.
  int start = countCrossings(buf, 0, 1600), end = countCrossings(buf, total - 1600, total);
  CHECK(start >= 95 && start <= 115);
  CHECK(end >= 275 && end <= 305);
  // Overall: average pitch 1000 Hz -> about 2000 sign changes in the second.
  int all = countCrossings(buf, 0, total);
  CHECK(all >= 1990 && all <= 2010);
  // Slides down work too, and long high notes don't overflow.
  std::vector<int16_t> down(2000 * 2);
  fillTone(8000, 20, rate, 0, 32000, 2000, &down[0], 100);
  CHECK(countCrossings(down, 0, 2000) > 1500);
}

static void testEffects() {
  printf("robot noise table, move reactions, clip names\n");
  for (uint8_t i = 0; i < SOUND_EFFECT_COUNT; i++) {
    const SoundEffect& fx = SOUND_EFFECTS[i];
    CHECK(fx.count > 0 && fx.count <= MAX_TONE_NOTES);
    uint32_t ms = 0;
    for (uint8_t k = 0; k < fx.count; k++) {
      ms += fx.notes[k].ms;
      CHECK(fx.notes[k].freq <= 8000 && fx.notes[k].to <= 8000 && fx.notes[k].ms >= 10);
    }
    CHECK(ms > 100 && ms < 2500);  // short noises
    CHECK(validClipName(fx.name));
    CHECK(findSoundEffect(fx.name) == &fx);
  }
  CHECK(findSoundEffect("nope") == nullptr);
  CHECK(FX_HELLO[0].to == 1400 && FX_HELLO[1].freq == 0 && FX_HELLO[1].to == 0);
  // Every built-in trick has a noise, and every reaction names a real noise.
  for (uint8_t i = 0; i < BUILTIN_MOVE_COUNT; i++) {
    const char* fx = reactionEffect(BUILTIN_MOVES[i].name);
    CHECK(fx != nullptr && findSoundEffect(fx) != nullptr);
  }
  CHECK(findSoundEffect(reactionEffect("boot")) && findSoundEffect(reactionEffect("lowbattery")));
  CHECK(reactionEffect("forward") == nullptr);  // no beep at every step
  CHECK(validClipName("wave") && validClipName("joke_1") && validClipName("good-night"));
  CHECK(!validClipName("") && !validClipName("Wave") && !validClipName("../x") && !validClipName("a b") &&
        !validClipName("a.wav") && !validClipName("abcdefghijklmnopqrstuvwxy"));
}

int main() {
  testWavHeader();
  testConverter();
  testTones();
  testSlides();
  testEffects();
  printf("%d checks, %d failed\n", checks, failures);
  return failures ? 1 : 0;
}
