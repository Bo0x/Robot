#pragma once
// ======================================================================
// Pick your board: set exactly one of these to 1.
// ======================================================================
#define BOARD_S2_MINI      1   // Lolin/WeMos S2 Mini, hand-wired (recommended DIY build)
#define BOARD_DISTRO_V3    0   // Sesame Distro Board V3 / V3.1 (ESP32-S3)
#define BOARD_DISTRO_V2    0   // Sesame Distro Board V2 (legacy)
#define BOARD_DISTRO_V1    0   // Sesame Distro Board V1 + ESP32-DevKitC (legacy)

#if (BOARD_S2_MINI + BOARD_DISTRO_V3 + BOARD_DISTRO_V2 + BOARD_DISTRO_V1) != 1
#error "Select exactly one board in board-config.h"
#endif

// Servo pins in channel order R1, R2, L1, L2, R4, R3, L3, L4.
#if BOARD_S2_MINI
  static const int SERVO_PINS[8] = {1, 2, 4, 6, 8, 10, 13, 14};
  #define I2C_SDA 33
  #define I2C_SCL 35
#elif BOARD_DISTRO_V3
  static const int SERVO_PINS[8] = {4, 5, 6, 7, 10, 11, 12, 13};
  #define I2C_SDA 8
  #define I2C_SCL 9
#elif BOARD_DISTRO_V2
  static const int SERVO_PINS[8] = {4, 5, 6, 7, 15, 16, 17, 18};
  #define I2C_SDA 8
  #define I2C_SCL 9
#elif BOARD_DISTRO_V1
  static const int SERVO_PINS[8] = {15, 2, 23, 19, 4, 16, 17, 18};
  #define I2C_SDA 21
  #define I2C_SCL 22
#endif

// ======================================================================
// Battery monitoring (optional)
// ======================================================================
// Wire a voltage divider from the battery + (after the switch) to a free ADC pin:
//   battery+ --[100k]--+--[33k]-- GND
//                      +--> BATTERY_ADC_PIN
// then set the pin below (e.g. 3 on the S2 Mini). -1 = no battery monitoring.
#define BATTERY_ADC_PIN    -1
#define BATTERY_DIVIDER    4.03f   // (100k + 33k) / 33k
#define BATTERY_LOW_V      6.8f    // 2S Li-ion: warning face below this
#define BATTERY_CUTOFF_V   6.4f    // stop moving and rest below this (protects the cells)

// ======================================================================
// Speaker (optional): MAX98357A I2S amplifier board + small speaker
// ======================================================================
// Wiring (see firmware/README.md, "Speaker"):
//   amp VIN -> 5V rail, GND -> GND, BCLK/LRC/DIN -> the pins below,
//   SD and GAIN unconnected (SD may go to SPEAKER_SD_PIN to switch the amp off).
// On the S2 Mini, 7 / 9 / 11 are free. Any free GPIO works on other boards.
// -1 = no speaker. With a speaker, Sesame Brain talks through the robot.
#ifndef SPEAKER_BCLK_PIN
#define SPEAKER_BCLK_PIN   -1   // e.g. 7 on the S2 Mini
#define SPEAKER_LRC_PIN    -1   // e.g. 9
#define SPEAKER_DIN_PIN    -1   // e.g. 11
#endif
#ifndef SPEAKER_SD_PIN
#define SPEAKER_SD_PIN     -1   // optional amplifier on/off pin
#endif
#define AUDIO_PORT         8081 // where sound is sent (TCP)
