#pragma once
// Helpers for the head firmware: cleaning up the microphone sound, and reading
// the first line of an HTTP request. Plain C++ with no Arduino dependencies,
// unit tested on a PC (firmware/tests/test_head.cpp).

#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <string>

// The microphone gives 16-bit samples with a constant offset and a low level.
// This removes the offset (a gentle high-pass at about 20 Hz, which also takes
// out rumble), applies a gain, and measures the loudness (0-100) for the
// level meter on the head's web page.
class MicFilter {
 public:
  explicit MicFilter(int gain = 4) : gain_(gain < 1 ? 1 : (gain > 64 ? 64 : gain)) {}

  // Filters samples in place; returns the peak level 0-100.
  int process(int16_t* s, size_t n) {
    int32_t peak = 0;
    for (size_t i = 0; i < n; i++) {
      // y[n] = x[n] - x[n-1] + a*y[n-1], a = 0.992 (fixed point, 1/1024 steps)
      int32_t x = s[i];
      if (!primed_) {  // start from the first sample: no click at the start
        lastIn_ = x;
        primed_ = true;
      }
      int32_t y = x - lastIn_ + (int32_t)(((int64_t)lastOut_ * 1016) / 1024);
      lastIn_ = x;
      lastOut_ = y;
      int32_t v = y * gain_;
      if (v > 32767) v = 32767;
      if (v < -32768) v = -32768;
      s[i] = (int16_t)v;
      int32_t a = v < 0 ? -v : v;
      if (a > peak) peak = a;
    }
    return (int)(peak * 100 / 32768);
  }

 private:
  int32_t gain_;
  int32_t lastIn_ = 0;
  int32_t lastOut_ = 0;
  bool primed_ = false;
};

// "GET /stream?key=abc HTTP/1.1" -> path "/stream", query "key=abc".
// Returns false if it isn't a GET request line.
inline bool parseRequestLine(const char* line, std::string& path, std::string& query) {
  if (strncmp(line, "GET ", 4) != 0) return false;
  const char* p = line + 4;
  const char* end = strchr(p, ' ');
  std::string target = end ? std::string(p, end - p) : std::string(p);
  size_t q = target.find('?');
  path = target.substr(0, q);
  query = q == std::string::npos ? "" : target.substr(q + 1);
  return !path.empty() && path[0] == '/';
}

// The value of `name` in a query string ("a=1&key=abc"), or "" (no % decoding:
// keys are letters and digits).
inline std::string queryParam(const std::string& query, const char* name) {
  size_t len = strlen(name);
  size_t pos = 0;
  while (pos <= query.size()) {
    size_t amp = query.find('&', pos);
    std::string part = query.substr(pos, amp == std::string::npos ? std::string::npos : amp - pos);
    if (part.size() > len && part.compare(0, len, name) == 0 && part[len] == '=') return part.substr(len + 1);
    if (amp == std::string::npos) break;
    pos = amp + 1;
  }
  return "";
}

// No key set: everyone on the home network may connect. Otherwise the key
// must match (compared in constant time).
inline bool keyMatches(const char* expected, const std::string& given) {
  size_t n = strlen(expected);
  if (n == 0) return true;
  if (given.size() != n) return false;
  unsigned char diff = 0;
  for (size_t i = 0; i < n; i++) diff |= (unsigned char)(expected[i] ^ given[i]);
  return diff == 0;
}
