#pragma once
#include <Arduino.h>
class ESP32PWM {
 public:
  static void allocateTimer(int timerNumber);
};
class Servo {
 public:
  int attach(int pin, int min, int max);
  void detach();
  void write(int value);
  bool attached();
  void setPeriodHertz(int hertz);
};
