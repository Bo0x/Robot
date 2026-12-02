#pragma once
#include <Arduino.h>
class DNSServer {
 public:
  bool start(uint16_t port, const String& domain, const IPAddress& ip);
  void processNextRequest();
};
