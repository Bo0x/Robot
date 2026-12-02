#pragma once
#include <Arduino.h>
class Adafruit_GFX : public Print {
 public:
  void drawBitmap(int16_t x, int16_t y, const uint8_t bitmap[], int16_t w, int16_t h, uint16_t color);
  void fillRect(int16_t x, int16_t y, int16_t w, int16_t h, uint16_t color);
  void setCursor(int16_t x, int16_t y);
  void setTextColor(uint16_t c);
  void setTextSize(uint8_t s);
  void setTextWrap(bool w);
};
