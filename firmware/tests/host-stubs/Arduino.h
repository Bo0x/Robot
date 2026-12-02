// Minimal stand-ins for the Arduino-ESP32 API, only to type-check the sketch on
// a PC (firmware/tests/run-host-tests.sh). Not used on the robot.
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <string>
#include <functional>
#include <algorithm>

#define PROGMEM
#define F(s) (reinterpret_cast<const __FlashStringHelper*>(s))
class __FlashStringHelper;
typedef bool boolean;
typedef uint8_t byte;

#define constrain(amt, low, high) ((amt) < (low) ? (low) : ((amt) > (high) ? (high) : (amt)))
using std::min;
using std::max;

unsigned long millis();
unsigned long micros();
void delay(unsigned long);
void yield();
long random(long);
long random(long, long);
void randomSeed(unsigned long);
uint32_t esp_random();
uint32_t analogReadMilliVolts(uint8_t pin);

class String {
 public:
  String() {}
  String(const char* s) : s_(s ? s : "") {}
  String(const String&) = default;
  explicit String(char c) : s_(1, c) {}
  explicit String(int v) : s_(std::to_string(v)) {}
  explicit String(unsigned int v) : s_(std::to_string(v)) {}
  explicit String(long v) : s_(std::to_string(v)) {}
  explicit String(unsigned long v) : s_(std::to_string(v)) {}
  String(float v, unsigned int decimals) { char b[32]; snprintf(b, sizeof b, "%.*f", decimals, v); s_ = b; }
  String& operator=(const String&) = default;
  String& operator=(const char* s) { s_ = s ? s : ""; return *this; }
  String& operator+=(const String& o) { s_ += o.s_; return *this; }
  String& operator+=(const char* o) { s_ += o; return *this; }
  String& operator+=(char c) { s_ += c; return *this; }
  friend String operator+(const String& a, const String& b) { String r(a); r += b; return r; }
  friend String operator+(const String& a, const char* b) { String r(a); r += b; return r; }
  friend String operator+(const char* a, const String& b) { String r(a); r += b; return r; }
  friend String operator+(const String& a, char b) { String r(a); r += b; return r; }
  bool operator==(const String& o) const { return s_ == o.s_; }
  bool operator==(const char* o) const { return s_ == o; }
  bool operator!=(const String& o) const { return s_ != o.s_; }
  bool operator!=(const char* o) const { return s_ != o; }
  char operator[](unsigned int i) const { return s_[i]; }
  unsigned int length() const { return s_.size(); }
  const char* c_str() const { return s_.c_str(); }
  bool reserve(unsigned int n) { s_.reserve(n); return true; }
  bool equalsIgnoreCase(const String& o) const { return strcasecmp(s_.c_str(), o.s_.c_str()) == 0; }
  bool startsWith(const String& p) const { return s_.compare(0, p.s_.size(), p.s_) == 0; }
  long toInt() const { return atol(s_.c_str()); }
  float toFloat() const { return atof(s_.c_str()); }
 private:
  std::string s_;
};

class IPAddress {
 public:
  IPAddress() {}
  String toString() const { return "0.0.0.0"; }
};

class Print {
 public:
  size_t print(const char*);
  size_t print(const String&);
  size_t print(const __FlashStringHelper*);
  size_t print(char);
  size_t print(int);
  size_t print(unsigned int);
  size_t print(long);
  size_t print(unsigned long);
  size_t print(double, int = 2);
  size_t print(const IPAddress&);
  template <typename T> size_t println(const T& v) { return print(v); }
  size_t println(double v, int d) { return print(v, d); }
  size_t println();
};

class HardwareSerial : public Print {
 public:
  void begin(unsigned long);
  int available();
  int read();
};
extern HardwareSerial Serial;

class EspClass {
 public:
  uint64_t getEfuseMac();
};
extern EspClass ESP;
