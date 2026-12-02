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
  bool endsWith(const String& p) const { return s_.size() >= p.s_.size() && s_.compare(s_.size() - p.s_.size(), p.s_.size(), p.s_) == 0; }
  int lastIndexOf(char c) const { size_t i = s_.rfind(c); return i == std::string::npos ? -1 : (int)i; }
  String substring(unsigned int from) const { return String(s_.substr(from < s_.size() ? from : s_.size()).c_str()); }
  String substring(unsigned int from, unsigned int to) const { return String(s_.substr(from, to - from).c_str()); }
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
  size_t printf(const char*, ...) __attribute__((format(printf, 2, 3)));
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

// FreeRTOS (as bundled with Arduino-ESP32)
typedef int BaseType_t;
typedef unsigned int UBaseType_t;
typedef uint32_t TickType_t;
typedef void* TaskHandle_t;
typedef void* QueueHandle_t;
typedef void (*TaskFunction_t)(void*);
#define pdTRUE 1
#define pdFALSE 0
#define pdPASS 1
#define portMAX_DELAY 0xFFFFFFFFu
#define pdMS_TO_TICKS(ms) ((TickType_t)(ms))
BaseType_t xTaskCreate(TaskFunction_t, const char*, uint32_t, void*, UBaseType_t, TaskHandle_t*);
void vTaskDelay(TickType_t);
QueueHandle_t xQueueCreate(UBaseType_t, UBaseType_t);
BaseType_t xQueueSend(QueueHandle_t, const void*, TickType_t);
BaseType_t xQueueReceive(QueueHandle_t, void*, TickType_t);
BaseType_t xQueueReset(QueueHandle_t);
BaseType_t xQueueOverwrite(QueueHandle_t, const void*);
UBaseType_t uxQueueMessagesWaiting(QueueHandle_t);
typedef int esp_err_t;
#define ESP_OK 0

// GPIO
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT 0
void pinMode(uint8_t, uint8_t);
void digitalWrite(uint8_t, uint8_t);
