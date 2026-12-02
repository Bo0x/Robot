// Optional speaker: a MAX98357A I2S amplifier board and a small speaker
// (wiring in firmware/README.md, "Speaker"). Set the pins in board-config.h.
//
// Three kinds of sound:
//  - From the PC: Sesame Brain (or anything else) opens a TCP connection to
//    port AUDIO_PORT (8081) and sends a 16-bit PCM WAV file. It is played
//    while it arrives (Wi-Fi is much faster than the sound, so nothing is
//    stored).
//  - Saved clips: WAV files in /sounds on the robot (uploaded once, e.g. by
//    Sesame Brain's /clips), played with no PC.
//  - Robot noises: beeps and chirps made here (sound-effects.h), no PC.
// Everything plays in its own task, so the robot keeps moving and the web
// page keeps working while it talks. A new sound interrupts the current one.
//
// Without a speaker (pins -1), the functions below do nothing.

#include "audio.h"
#include "sound-effects.h"
#include <LittleFS.h>

// Where saved clips live (also used without a speaker: clips can be uploaded
// and kept even before the speaker is fitted).
inline String clipPath(const char* name) { return String("/sounds/") + name + ".wav"; }

// Reads a saved clip (for readWavHeader and playback).
struct FileSource {
  File* file;
  bool read(uint8_t* buf, size_t n) { return file->read(buf, n) == n; }
  bool skip(size_t n) { return file->seek(file->position() + n); }
  int readSome(uint8_t* buf, size_t max) {
    size_t n = file->read(buf, max);
    return n > 0 ? (int)n : -1;
  }
};

#if SPEAKER_BCLK_PIN >= 0
#include <driver/i2s.h>

static const i2s_port_t SPEAKER_I2S = I2S_NUM_0;
static const size_t AUDIO_FRAMES = 256;
static const uint32_t TONE_RATE = 16000;

struct ClipRequest {
  char name[CLIP_NAME_MAX + 1];
};

static WiFiServer audioServer(AUDIO_PORT);
static QueueHandle_t toneQueue = nullptr;
static QueueHandle_t clipQueue = nullptr;  // holds at most one clip to play
static volatile bool speakerReady = false;
static volatile bool speakerPlaying = false;
static volatile bool speakerStopRequest = false;
static volatile int speakerVolume = 60;
static uint32_t speakerRate = 0;
static int16_t speakerOut[AUDIO_FRAMES * 2];

static void speakerAmp(bool on) {
#if SPEAKER_SD_PIN >= 0
  digitalWrite(SPEAKER_SD_PIN, on ? HIGH : LOW);
#else
  (void)on;
#endif
}

static void speakerSetRate(uint32_t rate) {
  if (rate != speakerRate) {
    i2s_set_clk(SPEAKER_I2S, rate, I2S_BITS_PER_SAMPLE_16BIT, I2S_CHANNEL_STEREO);
    speakerRate = rate;
  }
}

static void speakerWrite(const int16_t* frames, size_t count) {
  size_t written = 0;
  i2s_write(SPEAKER_I2S, frames, count * 4, &written, portMAX_DELAY);
}

static void speakerFinish() {
  i2s_zero_dma_buffer(SPEAKER_I2S);
  speakerPlaying = false;
}

// Something newer to play, or a stop: end the current sound.
static bool speakerInterrupted() {
  return speakerStopRequest || audioServer.hasClient() || uxQueueMessagesWaiting(toneQueue) > 0 ||
         uxQueueMessagesWaiting(clipQueue) > 0;
}

// Sound from the network. read() takes exactly n bytes (for the WAV header,
// with a timeout); readSome() takes what has arrived: >0 bytes, 0 = nothing
// yet, -1 = the sender is gone.
struct ClientSource {
  WiFiClient* client;
  unsigned long lastData;
  bool read(uint8_t* buf, size_t n) {
    unsigned long start = millis();
    size_t got = 0;
    while (got < n) {
      int r = client->read(buf + got, n - got);
      if (r > 0) {
        got += (size_t)r;
        continue;
      }
      if (!client->connected() || millis() - start > 2000) return false;
      vTaskDelay(1);
    }
    return true;
  }
  bool skip(size_t n) {
    uint8_t tmp[32];
    while (n > 0) {
      size_t k = n < sizeof(tmp) ? n : sizeof(tmp);
      if (!read(tmp, k)) return false;
      n -= k;
    }
    return true;
  }
  int readSome(uint8_t* buf, size_t max) {
    int avail = client->available();
    if (avail <= 0) {
      if (!client->connected() || millis() - lastData > 2000) return -1;
      return 0;
    }
    int n = client->read(buf, (size_t)avail < max ? (size_t)avail : max);
    if (n <= 0) return 0;
    lastData = millis();
    return n;
  }
};

// Plays PCM from a source whose WAV header has been read.
template <class Source>
static void speakerPlayPcm(Source& src, const WavFormat& fmt) {
  speakerSetRate(fmt.sampleRate);
  PcmConverter conv;
  conv.begin(fmt.channels, speakerVolume);
  uint32_t remaining = (fmt.dataBytes == 0 || fmt.dataBytes == 0xFFFFFFFFu) ? 0xFFFFFFFFu : fmt.dataBytes;
  uint8_t in[512];
  speakerPlaying = true;
  speakerAmp(true);
  while (remaining > 0 && !speakerInterrupted()) {
    size_t want = remaining < sizeof(in) ? remaining : sizeof(in);
    int n = src.readSome(in, want);
    if (n < 0) break;
    if (n == 0) {
      vTaskDelay(1);
      continue;
    }
    remaining -= (uint32_t)n;
    conv.setVolume(speakerVolume);
    size_t offset = 0;
    while (offset < (size_t)n) {
      size_t used = 0;
      size_t frames = conv.convert(in + offset, (size_t)n - offset, speakerOut, AUDIO_FRAMES, used);
      offset += used;
      if (frames) speakerWrite(speakerOut, frames);
    }
  }
  speakerFinish();
}

static void speakerPlayStream(WiFiClient& client) {
  client.setNoDelay(true);
  ClientSource src = {&client, millis()};
  WavFormat fmt;
  std::string err;
  if (readWavHeader(src, fmt, err)) speakerPlayPcm(src, fmt);
  else Serial.printf("Speaker: %s\n", err.c_str());
  client.stop();
}

static void speakerPlayClipFile(const char* name) {
  File f = LittleFS.open(clipPath(name), "r");
  if (!f) {
    Serial.printf("Speaker: no clip %s\n", name);
    return;
  }
  FileSource src = {&f};
  WavFormat fmt;
  std::string err;
  if (readWavHeader(src, fmt, err)) speakerPlayPcm(src, fmt);
  else Serial.printf("Speaker: clip %s: %s\n", name, err.c_str());
  f.close();
}

static void speakerPlayTones() {
  speakerSetRate(TONE_RATE);
  speakerPlaying = true;
  speakerAmp(true);
  ToneNote note;
  while (!speakerStopRequest && !audioServer.hasClient() && uxQueueMessagesWaiting(clipQueue) == 0 &&
         xQueueReceive(toneQueue, &note, 0) == pdTRUE) {
    uint32_t total = (uint32_t)note.ms * TONE_RATE / 1000;
    for (uint32_t pos = 0; pos < total; pos += AUDIO_FRAMES) {
      if (speakerStopRequest || audioServer.hasClient() || uxQueueMessagesWaiting(clipQueue) > 0) break;
      size_t count = total - pos < AUDIO_FRAMES ? total - pos : AUDIO_FRAMES;
      fillTone(note.freq, note.to, TONE_RATE, pos, total, count, speakerOut, speakerVolume);
      speakerWrite(speakerOut, count);
    }
  }
  speakerFinish();
}

static void speakerTask(void*) {
  unsigned long idleSince = millis();
  bool ampOn = true;
  for (;;) {
    ClipRequest clip;
    if (audioServer.hasClient()) {  // the PC comes first
      WiFiClient client = audioServer.available();
      speakerStopRequest = false;
      xQueueReset(toneQueue);  // old beeps and clips don't play after this sound
      xQueueReset(clipQueue);
      if (client) speakerPlayStream(client);
    } else if (xQueueReceive(clipQueue, &clip, 0) == pdTRUE) {
      speakerStopRequest = false;
      speakerPlayClipFile(clip.name);
    } else if (uxQueueMessagesWaiting(toneQueue) > 0) {
      speakerStopRequest = false;
      speakerPlayTones();
    } else {
      if (ampOn && millis() - idleSince > 2000) {  // quiet: switch the amplifier off (no hiss)
        speakerAmp(false);
        ampOn = false;
      }
      vTaskDelay(pdMS_TO_TICKS(10));
      continue;
    }
    idleSince = millis();
    ampOn = true;
  }
}

// Call once Wi-Fi is up. Returns false if the I2S driver can't start.
inline bool speakerBegin() {
#if SPEAKER_SD_PIN >= 0
  pinMode(SPEAKER_SD_PIN, OUTPUT);
  speakerAmp(false);
#endif
  i2s_config_t cfg;
  memset(&cfg, 0, sizeof(cfg));
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX);
  cfg.sample_rate = TONE_RATE;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;  // same sound on both sides (the amp mixes them)
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.dma_buf_count = 8;
  cfg.dma_buf_len = AUDIO_FRAMES;
  cfg.tx_desc_auto_clear = true;  // silence, not a buzz, when nothing is playing
  if (i2s_driver_install(SPEAKER_I2S, &cfg, 0, nullptr) != ESP_OK) return false;
  i2s_pin_config_t pins;
  memset(&pins, 0, sizeof(pins));
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = SPEAKER_BCLK_PIN;
  pins.ws_io_num = SPEAKER_LRC_PIN;
  pins.data_out_num = SPEAKER_DIN_PIN;
  pins.data_in_num = I2S_PIN_NO_CHANGE;
  if (i2s_set_pin(SPEAKER_I2S, &pins) != ESP_OK) return false;
  speakerRate = TONE_RATE;
  toneQueue = xQueueCreate(MAX_TONE_NOTES, sizeof(ToneNote));
  clipQueue = xQueueCreate(1, sizeof(ClipRequest));
  if (!toneQueue || !clipQueue) return false;
  audioServer.begin();
  audioServer.setNoDelay(true);
  if (xTaskCreate(speakerTask, "speaker", 6144, nullptr, 2, nullptr) != pdPASS) return false;
  speakerReady = true;
  return true;
}

inline bool speakerAvailable() { return speakerReady; }
inline bool speakerIsPlaying() { return speakerPlaying; }
inline void speakerSetVolume(int v) { speakerVolume = v < 0 ? 0 : (v > 100 ? 100 : v); }

inline void speakerStop() {
  if (!speakerReady) return;
  xQueueReset(toneQueue);
  xQueueReset(clipQueue);
  speakerStopRequest = true;
}

// Queues beeps; replaces any beeps or clip still waiting.
inline bool speakerTones(const ToneNote* notes, size_t count) {
  if (!speakerReady) return false;
  xQueueReset(clipQueue);
  xQueueReset(toneQueue);
  for (size_t i = 0; i < count && i < MAX_TONE_NOTES; i++) xQueueSend(toneQueue, &notes[i], 0);
  return true;
}

// Plays a saved clip (the name must be valid; a missing file is skipped).
inline bool speakerPlayClip(const char* name) {
  if (!speakerReady || !validClipName(name)) return false;
  ClipRequest r;
  memset(&r, 0, sizeof(r));
  strncpy(r.name, name, CLIP_NAME_MAX);
  xQueueReset(toneQueue);
  xQueueOverwrite(clipQueue, &r);
  return true;
}

#else  // no speaker

inline bool speakerBegin() { return false; }
inline bool speakerAvailable() { return false; }
inline bool speakerIsPlaying() { return false; }
inline void speakerSetVolume(int) {}
inline void speakerStop() {}
inline bool speakerTones(const ToneNote*, size_t) { return false; }
inline bool speakerPlayClip(const char*) { return false; }

#endif

// Plays a robot noise by name. Returns false if there is no such noise or no speaker.
inline bool speakerEffect(const char* name) {
  const SoundEffect* fx = findSoundEffect(name);
  return fx && speakerTones(fx->notes, fx->count);
}
