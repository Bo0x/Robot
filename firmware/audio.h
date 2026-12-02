#pragma once
// Sound processing for the optional speaker (speaker.h): reading WAV headers,
// turning PCM into the stereo frames the I2S amplifier wants (with volume),
// and making beeps. Plain C++ with no Arduino dependencies, so it is unit
// tested on a PC (tests/test_audio.cpp).

#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <string>

struct WavFormat {
  uint16_t channels = 0;
  uint32_t sampleRate = 0;
  uint16_t bitsPerSample = 0;
  uint32_t dataBytes = 0;  // 0 or 0xFFFFFFFF: unknown (play until the sender stops)
};

static const uint32_t AUDIO_MIN_RATE = 8000;
static const uint32_t AUDIO_MAX_RATE = 48000;

inline uint16_t rdLe16(const uint8_t* p) { return (uint16_t)(p[0] | (p[1] << 8)); }
inline uint32_t rdLe32(const uint8_t* p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

// Reads a WAV header up to the start of the sample data.
// Reader needs: bool read(uint8_t* buf, size_t n) and bool skip(size_t n).
template <class Reader>
bool readWavHeader(Reader& in, WavFormat& fmt, std::string& err) {
  uint8_t h[12];
  if (!in.read(h, 12)) { err = "no data"; return false; }
  if (memcmp(h, "RIFF", 4) != 0 || memcmp(h + 8, "WAVE", 4) != 0) { err = "not a WAV file"; return false; }
  bool haveFmt = false;
  for (int chunks = 0; chunks < 16; chunks++) {
    uint8_t c[8];
    if (!in.read(c, 8)) { err = "WAV header cut short"; return false; }
    uint32_t size = rdLe32(c + 4);
    if (memcmp(c, "fmt ", 4) == 0) {
      if (size < 16 || size > 64) { err = "bad fmt chunk"; return false; }
      uint8_t f[64];
      if (!in.read(f, size)) { err = "WAV header cut short"; return false; }
      uint16_t format = rdLe16(f);
      fmt.channels = rdLe16(f + 2);
      fmt.sampleRate = rdLe32(f + 4);
      fmt.bitsPerSample = rdLe16(f + 14);
      if (format == 0xFFFE && size >= 26) format = rdLe16(f + 24);  // WAVE_FORMAT_EXTENSIBLE
      if (format != 1) { err = "only PCM WAV is supported"; return false; }
      if (fmt.bitsPerSample != 16) { err = "only 16-bit WAV is supported"; return false; }
      if (fmt.channels < 1 || fmt.channels > 2) { err = "only mono or stereo WAV is supported"; return false; }
      if (fmt.sampleRate < AUDIO_MIN_RATE || fmt.sampleRate > AUDIO_MAX_RATE) {
        err = "sample rate must be 8000 to 48000";
        return false;
      }
      haveFmt = true;
      if (size & 1) in.skip(1);
    } else if (memcmp(c, "data", 4) == 0) {
      if (!haveFmt) { err = "data before fmt"; return false; }
      fmt.dataBytes = size;
      return true;
    } else {
      if (!in.skip(size + (size & 1))) { err = "WAV header cut short"; return false; }
    }
  }
  err = "no data chunk";
  return false;
}

// Volume 0..100 -> gain in 1/256 (perceived loudness is roughly quadratic).
inline int32_t volumeGain(int volume) {
  if (volume < 0) volume = 0;
  if (volume > 100) volume = 100;
  return (int32_t)volume * volume * 256 / 10000;
}

inline int16_t scaleSample(int32_t s, int32_t gain) {
  int32_t v = (s * gain) / 256;
  if (v > 32767) v = 32767;
  if (v < -32768) v = -32768;
  return (int16_t)v;
}

// Turns a byte stream of 16-bit little-endian PCM (1 or 2 channels) into
// stereo frames (same sound on both sides) at the given volume. Reads may end
// in the middle of a frame; the leftover bytes are kept for the next call.
class PcmConverter {
 public:
  void begin(uint16_t channels, int volume) {
    channels_ = channels == 2 ? 2 : 1;
    gain_ = volumeGain(volume);
    carryLen_ = 0;
  }
  void setVolume(int volume) { gain_ = volumeGain(volume); }

  // Converts up to `len` input bytes; writes interleaved L/R samples to `out`
  // (room for `outFrames` frames). Returns the number of frames written and
  // sets `used` to the input bytes consumed.
  size_t convert(const uint8_t* in, size_t len, int16_t* out, size_t outFrames, size_t& used) {
    const size_t frameBytes = 2 * channels_;
    size_t frames = 0;
    used = 0;
    while (frames < outFrames) {
      uint8_t f[4];
      if (carryLen_ > 0) {
        size_t need = frameBytes - carryLen_;
        if (len - used < need) {
          memcpy(carry_ + carryLen_, in + used, len - used);
          carryLen_ += len - used;
          used = len;
          break;
        }
        memcpy(f, carry_, carryLen_);
        memcpy(f + carryLen_, in + used, need);
        used += need;
        carryLen_ = 0;
      } else {
        if (len - used < frameBytes) {
          memcpy(carry_, in + used, len - used);
          carryLen_ = len - used;
          used = len;
          break;
        }
        memcpy(f, in + used, frameBytes);
        used += frameBytes;
      }
      int32_t s = (int16_t)rdLe16(f);
      if (channels_ == 2) s = (s + (int16_t)rdLe16(f + 2)) / 2;
      int16_t v = scaleSample(s, gain_);
      out[2 * frames] = v;
      out[2 * frames + 1] = v;
      frames++;
    }
    return frames;
  }

 private:
  uint16_t channels_ = 1;
  int32_t gain_ = 256;
  uint8_t carry_[4];
  size_t carryLen_ = 0;
};

// A beep: a soft square wave with short fade-in/out so it doesn't click.
// Fills `count` stereo frames starting at frame `start` of a note lasting
// `total` frames. freq 0 = silence. If `to` is set (and not freq), the pitch
// slides smoothly from freq to `to` over the note (robot "bwoop" noises).
inline void fillTone(uint16_t freq, uint16_t to, uint32_t rate, uint32_t start, uint32_t total, size_t count,
                     int16_t* out, int volume) {
  const int32_t gain = volumeGain(volume);
  const uint32_t fade = rate / 200;  // 5 ms
  if (to == 0) to = freq;
  for (size_t i = 0; i < count; i++) {
    uint32_t n = start + (uint32_t)i;
    int32_t v = 0;
    if (freq > 0 && n < total) {
      // Half-cycles so far, for a pitch going linearly from freq to `to`:
      // 2 * (freq*n + (to-freq)*n^2 / (2*total)) / rate, in whole numbers.
      int64_t num = 2 * (int64_t)freq * n * total + ((int64_t)to - freq) * (int64_t)n * n;
      uint64_t halfCycles = (uint64_t)(num / ((int64_t)total * rate));
      v = (halfCycles & 1) ? -9000 : 9000;
      uint32_t edge = n < total - n ? n : total - n;
      if (edge < fade) v = v * (int32_t)edge / (int32_t)fade;
    }
    int16_t s = scaleSample(v, gain);
    out[2 * i] = s;
    out[2 * i + 1] = s;
  }
}

struct ToneNote {
  uint16_t freq;  // Hz, 0 = rest
  uint16_t ms;
  uint16_t to;    // Hz at the end of the note (a slide); 0 = same as freq
  constexpr ToneNote(uint16_t f = 0, uint16_t m = 0, uint16_t t = 0) : freq(f), ms(m), to(t) {}
};

static const uint8_t MAX_TONE_NOTES = 32;
