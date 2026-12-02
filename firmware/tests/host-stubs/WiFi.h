#pragma once
#include <Arduino.h>
typedef enum { WL_IDLE_STATUS, WL_NO_SSID_AVAIL, WL_SCAN_COMPLETED, WL_CONNECTED, WL_CONNECT_FAILED, WL_CONNECTION_LOST, WL_DISCONNECTED } wl_status_t;
typedef enum { WIFI_OFF, WIFI_STA, WIFI_AP, WIFI_AP_STA } wifi_mode_t;
typedef enum { WIFI_AUTH_OPEN, WIFI_AUTH_WEP, WIFI_AUTH_WPA_PSK } wifi_auth_mode_t;
#define WIFI_SCAN_RUNNING (-1)
#define WIFI_SCAN_FAILED (-2)
class WiFiClass {
 public:
  void persistent(bool);
  bool mode(wifi_mode_t);
  wifi_mode_t getMode();
  bool setHostname(const char*);
  bool setSleep(bool);
  bool setAutoReconnect(bool);
  wl_status_t begin(const char* ssid, const char* pass);
  wl_status_t status();
  bool disconnect(bool wifioff = false);
  IPAddress localIP();
  IPAddress softAPIP();
  bool softAP(const char* ssid, const char* pass);
  String SSID();
  String SSID(uint8_t i);
  int32_t RSSI();
  int32_t RSSI(uint8_t i);
  wifi_auth_mode_t encryptionType(uint8_t i);
  int16_t scanNetworks(bool async = false);
  int16_t scanComplete();
  void scanDelete();
};
extern WiFiClass WiFi;

class WiFiClient : public Print {
 public:
  int available();
  int read();
  int read(uint8_t* buf, size_t size);
  size_t write(const uint8_t* buf, size_t size);
  uint8_t connected();
  void stop();
  int setNoDelay(bool);
  explicit operator bool();
};
class WiFiServer {
 public:
  explicit WiFiServer(uint16_t port);
  void begin();
  void setNoDelay(bool);
  bool hasClient();
  WiFiClient available();
};
