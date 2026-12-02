#pragma once
#include <Arduino.h>
class File : public Print {
 public:
  explicit operator bool() const;
  bool isDirectory();
  File openNextFile(const char* mode = "r");
  String readString();
  const char* name() const;
  void close();
};
class LittleFSFS {
 public:
  bool begin(bool formatOnFail = false);
  File open(const String& path, const char* mode = "r");
  bool exists(const String& path);
  bool mkdir(const String& path);
  bool remove(const String& path);
};
extern LittleFSFS LittleFS;
