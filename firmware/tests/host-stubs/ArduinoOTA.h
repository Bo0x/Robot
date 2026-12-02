#pragma once
#include <Arduino.h>
class ArduinoOTAClass {
 public:
  typedef std::function<void(void)> THandlerFunction;
  ArduinoOTAClass& setHostname(const char* hostname);
  ArduinoOTAClass& setPassword(const char* password);
  ArduinoOTAClass& setMdnsEnabled(bool enabled);
  ArduinoOTAClass& onStart(THandlerFunction fn);
  void begin();
  void handle();
};
extern ArduinoOTAClass ArduinoOTA;
