// Sesame Head: the robot's eyes and ears.
//
// A Seeed Studio XIAO ESP32S3 Sense (camera + microphone + Wi-Fi, 21x17 mm)
// fixed to the front of the robot and powered from its 5 V rail. It joins the
// home Wi-Fi and lets Sesame Brain on the PC (which can be in another room):
//   - listen through its microphone:   http://sesame-head.local:82/mic
//     (16 kHz, 16-bit mono raw PCM, sent continuously while connected)
//   - see through its camera:          http://sesame-head.local:81/stream
//     (MJPEG, for copy-me; the camera only runs while someone watches)
//   - check it:                        http://sesame-head.local  (picture + mic level)
// The orange LED is on while the microphone or camera is sending to the PC.
//
// Arduino IDE: board "XIAO_ESP32S3", Tools > PSRAM: "OPI PSRAM". Settings in
// head-config.h. Setup guide: firmware/sesame-head/README.md.

#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <esp_camera.h>
#include <driver/i2s.h>
#include "head-config.h"
#if CAMERA_ROTATE != 0 && CAMERA_ROTATE != 90 && CAMERA_ROTATE != 180 && CAMERA_ROTATE != 270
#error "CAMERA_ROTATE must be 0, 90, 180 or 270 (head-config.h)"
#endif
#include "head-util.h"

#define HEAD_FIRMWARE "1.0"

static const uint16_t CAMERA_PORT = 81;
static const uint16_t MIC_PORT = 82;
static const uint32_t MIC_RATE = 16000;
static const int LED_PIN = 21;           // user LED, lit when LOW
static const int MIC_CLK_PIN = 42;       // PDM microphone on the Sense board
static const int MIC_DATA_PIN = 41;
static const unsigned long CAMERA_IDLE_OFF_MS = 15000;  // camera off when unused (it gets warm)

// Camera pins of the XIAO ESP32S3 Sense.
#define CAM_PIN_XCLK  10
#define CAM_PIN_SIOD  40
#define CAM_PIN_SIOC  39
#define CAM_PIN_D7    48
#define CAM_PIN_D6    11
#define CAM_PIN_D5    12
#define CAM_PIN_D4    14
#define CAM_PIN_D3    16
#define CAM_PIN_D2    18
#define CAM_PIN_D1    17
#define CAM_PIN_D0    15
#define CAM_PIN_VSYNC 38
#define CAM_PIN_HREF  47
#define CAM_PIN_PCLK  13

WebServer server(80);
WiFiServer cameraServer(CAMERA_PORT);
WiFiServer micServer(MIC_PORT);

volatile bool micOk = false;
volatile bool cameraOn = false;
volatile bool cameraFailed = false;
volatile bool micStreaming = false;
volatile bool cameraStreaming = false;
volatile int micLevel = 0;
volatile unsigned long cameraLastUsed = 0;

// ----------------------------------------------------------------------
// Small helpers
// ----------------------------------------------------------------------

void updateLed() {
  digitalWrite(LED_PIN, (micStreaming || cameraStreaming) ? LOW : HIGH);
}

// Reads the request line and skips the headers. Returns false on timeout.
bool readRequest(WiFiClient& c, std::string& path, std::string& query) {
  char line[160];
  size_t len = 0;
  bool firstLine = true, lineEmpty = true;
  unsigned long start = millis();
  while (millis() - start < 2000) {
    if (!c.connected()) return false;
    int ch = c.read();
    if (ch < 0) {
      vTaskDelay(1);
      continue;
    }
    if (ch == '\r') continue;
    if (ch == '\n') {
      if (firstLine) {
        line[len] = 0;
        if (!parseRequestLine(line, path, query)) return false;
        firstLine = false;
      } else if (lineEmpty) {
        return true;  // end of headers
      }
      lineEmpty = true;
      continue;
    }
    lineEmpty = false;
    if (firstLine && len < sizeof(line) - 1) line[len++] = (char)ch;
  }
  return false;
}

void sendSimple(WiFiClient& c, const char* status, const char* body) {
  c.printf("HTTP/1.1 %s\r\nContent-Type: text/plain\r\nConnection: close\r\nContent-Length: %u\r\n\r\n%s",
           status, (unsigned)strlen(body), body);
}

// ----------------------------------------------------------------------
// Microphone: always recording (for the level meter), sent to one listener
// ----------------------------------------------------------------------

bool micBegin() {
  i2s_config_t cfg;
  memset(&cfg, 0, sizeof(cfg));
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX | I2S_MODE_PDM);
  cfg.sample_rate = MIC_RATE;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.dma_buf_count = 8;
  cfg.dma_buf_len = 256;
  if (i2s_driver_install(I2S_NUM_0, &cfg, 0, nullptr) != ESP_OK) return false;
  i2s_pin_config_t pins;
  memset(&pins, 0, sizeof(pins));
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = I2S_PIN_NO_CHANGE;
  pins.ws_io_num = MIC_CLK_PIN;  // in PDM mode this is the microphone clock
  pins.data_out_num = I2S_PIN_NO_CHANGE;
  pins.data_in_num = MIC_DATA_PIN;
  return i2s_set_pin(I2S_NUM_0, &pins) == ESP_OK;
}

void micTask(void*) {
  static int16_t buf[256];  // 16 ms
  MicFilter filter(MIC_GAIN);
  WiFiClient listener;
  for (;;) {
    if (micServer.hasClient()) {
      WiFiClient c = micServer.available();
      std::string path, query;
      if (!readRequest(c, path, query)) {
        c.stop();
      } else if (!keyMatches(HEAD_KEY, queryParam(query, "key"))) {
        sendSimple(c, "403 Forbidden", "wrong key (HEAD_KEY)\n");
        c.stop();
      } else if (path != "/mic") {
        sendSimple(c, "404 Not Found", "try /mic\n");
        c.stop();
      } else {
        if (listener) listener.stop();  // the newest listener wins
        listener = c;
        listener.setNoDelay(true);
        listener.print("HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n"
                       "X-Audio-Format: s16le;rate=16000;channels=1\r\nConnection: close\r\n\r\n");
      }
    }
    size_t got = 0;
    if (i2s_read(I2S_NUM_0, buf, sizeof(buf), &got, pdMS_TO_TICKS(100)) != ESP_OK || got == 0) continue;
    size_t n = got / 2;
    micLevel = filter.process(buf, n);
    bool sending = false;
    if (listener && listener.connected()) {
      if (listener.write((const uint8_t*)buf, n * 2) == n * 2) sending = true;
      else listener.stop();  // the PC went away
    }
    if (sending != micStreaming) {
      micStreaming = sending;
      updateLed();
    }
  }
}

// ----------------------------------------------------------------------
// Camera: started when someone asks for a picture, stopped when unused
// ----------------------------------------------------------------------

bool cameraStart() {
  if (cameraOn) return true;
  camera_config_t cfg;
  memset(&cfg, 0, sizeof(cfg));
  cfg.ledc_channel = LEDC_CHANNEL_0;
  cfg.ledc_timer = LEDC_TIMER_0;
  cfg.pin_d0 = CAM_PIN_D0;
  cfg.pin_d1 = CAM_PIN_D1;
  cfg.pin_d2 = CAM_PIN_D2;
  cfg.pin_d3 = CAM_PIN_D3;
  cfg.pin_d4 = CAM_PIN_D4;
  cfg.pin_d5 = CAM_PIN_D5;
  cfg.pin_d6 = CAM_PIN_D6;
  cfg.pin_d7 = CAM_PIN_D7;
  cfg.pin_xclk = CAM_PIN_XCLK;
  cfg.pin_pclk = CAM_PIN_PCLK;
  cfg.pin_vsync = CAM_PIN_VSYNC;
  cfg.pin_href = CAM_PIN_HREF;
  cfg.pin_sccb_sda = CAM_PIN_SIOD;
  cfg.pin_sccb_scl = CAM_PIN_SIOC;
  cfg.pin_pwdn = -1;
  cfg.pin_reset = -1;
  cfg.xclk_freq_hz = 20000000;
  cfg.pixel_format = PIXFORMAT_JPEG;
  cfg.frame_size = FRAMESIZE_VGA;  // 640x480: plenty for finding arms
  cfg.jpeg_quality = 12;
  cfg.fb_count = 2;
  cfg.fb_location = CAMERA_FB_IN_PSRAM;
  cfg.grab_mode = CAMERA_GRAB_LATEST;  // always the newest picture: no lag
  if (esp_camera_init(&cfg) != ESP_OK) {
    cameraFailed = true;
    Serial.println("Camera failed to start: check the camera ribbon and that PSRAM is enabled (Tools > PSRAM: OPI PSRAM).");
    return false;
  }
  sensor_t* s = esp_camera_sensor_get();
  if (s) {
    s->set_vflip(s, CAMERA_VFLIP);
    s->set_hmirror(s, CAMERA_HMIRROR);
  }
  cameraFailed = false;
  cameraOn = true;
  return true;
}

void cameraStop() {
  if (!cameraOn) return;
  esp_camera_deinit();
  cameraOn = false;
}

void sendJpeg(WiFiClient& c) {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    sendSimple(c, "503 Service Unavailable", "no picture\n");
    return;
  }
  c.printf("HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\nConnection: close\r\n\r\n",
           (unsigned)fb->len);
  c.write(fb->buf, fb->len);
  esp_camera_fb_return(fb);
}

// MJPEG: one JPEG after another until the viewer leaves or a new one arrives.
void streamMjpeg(WiFiClient& c) {
  c.print("HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=frame\r\n"
          "Cache-Control: no-cache\r\nAccess-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n");
  cameraStreaming = true;
  updateLed();
  while (c.connected() && !cameraServer.hasClient()) {
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) {
      vTaskDelay(pdMS_TO_TICKS(20));
      continue;
    }
    c.printf("--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", (unsigned)fb->len);
    bool ok = c.write(fb->buf, fb->len) == fb->len;
    esp_camera_fb_return(fb);
    if (!ok || c.print("\r\n") != 2) break;
    cameraLastUsed = millis();
  }
  cameraStreaming = false;
  updateLed();
}

void cameraTask(void*) {
  for (;;) {
    if (cameraServer.hasClient()) {
      WiFiClient c = cameraServer.available();
      std::string path, query;
      if (!readRequest(c, path, query)) {
        // timed out or not a GET
      } else if (!keyMatches(HEAD_KEY, queryParam(query, "key"))) {
        sendSimple(c, "403 Forbidden", "wrong key (HEAD_KEY)\n");
      } else if (path != "/stream" && path != "/capture") {
        sendSimple(c, "404 Not Found", "try /stream or /capture\n");
      } else if (!cameraStart()) {
        sendSimple(c, "503 Service Unavailable", "camera not working (see the Serial Monitor)\n");
      } else if (path == "/stream") {
        streamMjpeg(c);
      } else {
        sendJpeg(c);
      }
      c.stop();
      cameraLastUsed = millis();
      continue;
    }
    if (cameraOn && millis() - cameraLastUsed > CAMERA_IDLE_OFF_MS) cameraStop();
    vTaskDelay(pdMS_TO_TICKS(20));
  }
}

// ----------------------------------------------------------------------
// Web page (port 80): status and a preview to aim the camera
// ----------------------------------------------------------------------

String keyArg() {
  return String(HEAD_KEY).length() ? String("?key=") + HEAD_KEY : String("");
}

bool webKeyOk() {
  return keyMatches(HEAD_KEY, std::string(server.arg("key").c_str()));
}

void handleStatus() {
  String json = "{\"head\":true,\"firmware\":\"" HEAD_FIRMWARE "\"";
  json += ",\"mic\":" + String(micOk ? "true" : "false");
  json += ",\"micLevel\":" + String(micLevel);
  json += ",\"micStreaming\":" + String(micStreaming ? "true" : "false");
  json += ",\"camera\":" + String(cameraFailed ? "false" : "true");
  json += ",\"cameraStreaming\":" + String(cameraStreaming ? "true" : "false");
  json += ",\"key\":" + String(String(HEAD_KEY).length() ? "true" : "false");
  json += ",\"rotate\":" + String(CAMERA_ROTATE);
  json += ",\"micPort\":" + String(MIC_PORT) + ",\"cameraPort\":" + String(CAMERA_PORT);
  json += ",\"rssi\":" + String(WiFi.RSSI()) + "}";
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.send(200, "application/json", json);
}

void handleRoot() {
  if (!webKeyOk()) {
    server.send(403, "text/plain", "Add ?key=... (HEAD_KEY) to the address.");
    return;
  }
  String host = WiFi.localIP().toString();
  String page =
      "<!doctype html><html><head><meta name=viewport content='width=device-width'>"
      "<title>Sesame Head</title><style>body{font-family:sans-serif;background:#222;color:#eee;"
      "text-align:center;margin:16px}img{width:100%;max-width:640px;border-radius:8px;background:#000;"
      "transform:rotate(" + String(CAMERA_ROTATE) + "deg)}"
      ".side{max-width:420px;margin:90px auto}"
      "#bar{height:14px;background:#333;border-radius:7px;max-width:640px;margin:8px auto}"
      "#lvl{height:14px;width:0;background:#ff8c42;border-radius:7px}</style></head><body>"
      "<h3>Sesame's eyes and ears</h3>"
      "<p><button onclick=\"document.getElementById('cam').src='http://" + host + ":81/stream" + keyArg() +
      "'\">Show the camera</button></p><img id=cam alt=''" +
      String(CAMERA_ROTATE % 180 ? " class=side" : "") + ">"
      "<p>Microphone level (talk or clap):</p><div id=bar><div id=lvl></div></div>"
      "<p id=info></p><script>setInterval(()=>fetch('/status').then(r=>r.json()).then(d=>{"
      "document.getElementById('lvl').style.width=d.micLevel+'%';"
      "document.getElementById('info').textContent=(d.micStreaming?'Sesame Brain is listening. ':'Sesame Brain is not connected. ')"
      "+'Wi-Fi signal '+d.rssi+' dBm'+(d.camera?'':' - camera problem, see Serial Monitor');}),500)</script>"
      "</body></html>";
  server.send(200, "text/html", page);
}

// ----------------------------------------------------------------------

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, HIGH);

  if (strlen(HEAD_WIFI_SSID) == 0) {
    Serial.println("Set HEAD_WIFI_SSID and HEAD_WIFI_PASS in head-config.h, then flash again.");
  }
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(HEAD_HOSTNAME);
  WiFi.setSleep(false);  // Wi-Fi power saving adds lag to sound and pictures
  WiFi.setAutoReconnect(true);
  WiFi.begin(HEAD_WIFI_SSID, HEAD_WIFI_PASS);
  Serial.print("Connecting to Wi-Fi");
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) {
    digitalWrite(LED_PIN, (i & 1) ? HIGH : LOW);  // blinks while connecting
    delay(250);
    Serial.print(".");
  }
  digitalWrite(LED_PIN, HIGH);
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\nConnected: http://" HEAD_HOSTNAME ".local  (" + WiFi.localIP().toString() + ")");
  } else {
    Serial.println("\nNo Wi-Fi yet (wrong name or password, or a 5 GHz network?). Still trying.");
  }
  if (MDNS.begin(HEAD_HOSTNAME)) MDNS.addService("http", "tcp", 80);

  micOk = micBegin();
  if (!micOk) Serial.println("Microphone failed to start.");
  micServer.begin();
  cameraServer.begin();
  if (micOk) xTaskCreate(micTask, "mic", 6144, nullptr, 3, nullptr);
  xTaskCreate(cameraTask, "camera", 8192, nullptr, 2, nullptr);

  server.on("/", handleRoot);
  server.on("/status", handleStatus);
  server.onNotFound([]() { server.send(404, "text/plain", "Not found"); });
  server.begin();
}

void loop() {
  server.handleClient();
  delay(2);
}
