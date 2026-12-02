#pragma once
#include <Arduino.h>
#define HTTP_UPLOAD_BUFLEN 1436
enum HTTPUploadStatus { UPLOAD_FILE_START, UPLOAD_FILE_WRITE, UPLOAD_FILE_END, UPLOAD_FILE_ABORTED };
typedef struct {
  HTTPUploadStatus status;
  String filename;
  String name;
  String type;
  size_t totalSize;
  size_t currentSize;
  uint8_t buf[HTTP_UPLOAD_BUFLEN];
} HTTPUpload;
typedef enum { HTTP_ANY, HTTP_GET, HTTP_HEAD, HTTP_POST, HTTP_PUT, HTTP_PATCH, HTTP_DELETE, HTTP_OPTIONS } HTTPMethod;
class WebServer {
 public:
  typedef std::function<void(void)> THandlerFunction;
  explicit WebServer(int port);
  void begin();
  void handleClient();
  void on(const String& uri, THandlerFunction fn);
  void on(const String& uri, HTTPMethod method, THandlerFunction fn);
  void on(const String& uri, HTTPMethod method, THandlerFunction fn, THandlerFunction ufn);
  HTTPUpload& upload();
  void onNotFound(THandlerFunction fn);
  String arg(const String& name);
  bool hasArg(const String& name);
  HTTPMethod method();
  String uri();
  void send(int code, const char* contentType, const String& content);
  void send(int code, const String& contentType, const String& content);
  void sendHeader(const String& name, const String& value, bool first = false);
};
