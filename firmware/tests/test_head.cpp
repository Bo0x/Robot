// Unit tests for the head firmware helpers (sesame-head/head-util.h).
// Built and run by tests/run-host-tests.sh.

#include <math.h>
#include <stdio.h>
#include <vector>

#include "../sesame-head/head-util.h"

static int failures = 0, checks = 0;
#define CHECK(cond)                                                     \
  do {                                                                  \
    checks++;                                                           \
    if (!(cond)) {                                                      \
      failures++;                                                       \
      printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);          \
    }                                                                   \
  } while (0)

static void testMicFilter() {
  printf("microphone clean-up\n");
  // A constant offset (what the PDM microphone gives in silence) fades to zero.
  MicFilter f(8);
  std::vector<int16_t> s(16000, 1200);
  f.process(s.data(), s.size());
  CHECK(abs(s.back()) < 20);
  // A voice-like 300 Hz tone passes, made 8x louder.
  MicFilter g(8);
  std::vector<int16_t> t(16000);
  for (size_t i = 0; i < t.size(); i++) t[i] = (int16_t)(500 + 1000 * sin(2 * M_PI * 300 * i / 16000.0));
  int level = g.process(t.data(), t.size());
  int peak = 0;
  for (size_t i = 8000; i < t.size(); i++) peak = abs(t[i]) > peak ? abs(t[i]) : peak;
  CHECK(peak > 7500 && peak < 8300);
  CHECK(level >= 22 && level <= 26);  // 8000 / 32768
  // Too loud: clipped, not wrapped around.
  MicFilter h(64);
  std::vector<int16_t> in(1600), loud(1600);
  for (size_t i = 0; i < in.size(); i++) in[i] = (int16_t)(20000 * sin(2 * M_PI * 300 * i / 16000.0));
  loud = in;
  CHECK(h.process(loud.data(), loud.size()) >= 99);
  bool sane = true;
  for (size_t i = 0; i < in.size(); i++) {
    if (abs(in[i]) > 10000 && (in[i] > 0) != (loud[i] > 0)) sane = false;  // a wrap-around flips the sign
  }
  CHECK(sane);
  MicFilter clamp(0);  // gain is kept within 1-64
  int16_t step[2] = {0, 100};
  clamp.process(step, 2);
  CHECK(step[0] == 0 && step[1] == 100);
}

static void testRequests() {
  printf("requests and keys\n");
  std::string path, query;
  CHECK(parseRequestLine("GET /mic?key=abc123 HTTP/1.1", path, query));
  CHECK(path == "/mic" && query == "key=abc123");
  CHECK(parseRequestLine("GET /stream HTTP/1.0", path, query) && path == "/stream" && query.empty());
  CHECK(!parseRequestLine("POST /mic HTTP/1.1", path, query));
  CHECK(!parseRequestLine("GET nothing", path, query));
  CHECK(queryParam("a=1&key=xyz&b=2", "key") == "xyz");
  CHECK(queryParam("keyx=1&key=", "key") == "");
  CHECK(queryParam("monkey=1", "key") == "");
  CHECK(queryParam("", "key") == "");
  CHECK(keyMatches("", "") && keyMatches("", "anything"));  // no key set: open
  CHECK(keyMatches("s3same", "s3same"));
  CHECK(!keyMatches("s3same", "") && !keyMatches("s3same", "s3samE") && !keyMatches("s3same", "s3same1"));
}

int main() {
  testMicFilter();
  testRequests();
  printf("%d checks, %d failed\n", checks, failures);
  return failures ? 1 : 0;
}
