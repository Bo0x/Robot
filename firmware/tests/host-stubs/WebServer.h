#pragma once
#include <Arduino.h>
typedef enum { HTTP_ANY, HTTP_GET, HTTP_HEAD, HTTP_POST, HTTP_PUT, HTTP_PATCH, HTTP_DELETE, HTTP_OPTIONS } HTTPMethod;
class WebServer {
 public:
  typedef std::function<void(void)> THandlerFunction;
  explicit WebServer(int port);
  void begin();
  void handleClient();
  void on(const String& uri, THandlerFunction fn);
  void on(const String& uri, HTTPMethod method, THandlerFunction fn);
  void onNotFound(THandlerFunction fn);
  String arg(const String& name);
  bool hasArg(const String& name);
  HTTPMethod method();
  String uri();
  void send(int code, const char* contentType, const String& content);
  void send(int code, const String& contentType, const String& content);
  void sendHeader(const String& name, const String& value, bool first = false);
};
