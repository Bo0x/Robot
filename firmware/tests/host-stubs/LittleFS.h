#pragma once
#include <Arduino.h>
class File : public Print {
 public:
  explicit operator bool() const;
  bool isDirectory();
  File openNextFile(const char* mode = "r");
  String readString();
  size_t read(uint8_t* buf, size_t size);
  size_t write(const uint8_t* buf, size_t size);
  bool seek(uint32_t pos);
  size_t position() const;
  size_t size() const;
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
  bool rename(const String& from, const String& to);
  size_t totalBytes();
  size_t usedBytes();
};
extern LittleFSFS LittleFS;
