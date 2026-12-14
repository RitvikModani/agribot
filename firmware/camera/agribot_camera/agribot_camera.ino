/*
  AgriBot camera firmware v2 — AI-Thinker ESP32-CAM

  Polls the AgriBot API for what to do, captures 640x480 JPEGs and uploads the
  raw bytes over verified HTTPS. No Wi-Fi password, URL or token lives in this
  file: they are entered once in the "AgriBot-Setup" portal and kept in NVS.

  Portal opens on first boot, or press RST twice within 3 s.
  Serial (115200): c = capture now, p = print config, r = forget config + portal.
  Board: "AI Thinker ESP32-CAM" (PSRAM enabled). See docs/firmware.md.
*/
#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <WiFiManager.h>
#include <esp_system.h>
#include <esp_task_wdt.h>
#include "driver/ledc.h"
#include "esp_camera.h"
#include "esp_http_server.h"
#include "img_converters.h"
#include "ca_cert.h"
#include "offline_queue.h"
#include "field_safety.h"

// AI-Thinker camera pins
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

constexpr int STATUS_LED = 33;  // red LED, active low
constexpr uint32_t POLL_MS = 2000;
constexpr uint32_t AUTH_BACKOFF_MS = 30000;
constexpr uint32_t WIFI_REBOOT_MS = 60000;
constexpr uint32_t DOUBLE_RESET_WINDOW_MS = 3000;
// If loop() stops coming round for this long (a hung TLS read, a stuck camera call), the board restarts.
// The longest honest wait is an upload: 3 tries x 20 s timeout, plus TLS handshakes of up to ~18 s each.
constexpr uint32_t LOOP_WATCHDOG_S = 150;
constexpr long STALE_REQUEST_S = 30;
constexpr int UPLOAD_ATTEMPTS = 3;
constexpr int HTTP_TIMEOUT_MS = 20000;
// 0-100, for sensors without a JPEG encoder. 60 keeps a 1280x720 photo near 27 KB (80 gave ~45 KB, which a
// weak phone-hotspot uplink couldn't send); Gemini gains more from the resolution than from JPEG polish.
constexpr int SOFT_JPEG_QUALITY = 60;
// A capture takes frames until two in a row differ by at most this much mean brightness (0-255), up to the max.
constexpr int SETTLED_LUMA_STEP = 6;
constexpr int MAX_SETTLE_FRAMES = 6;
// Offline-first: frames that can't be sent wait in PSRAM (a VGA JPEG is 25-45 KB, so ~60 fit) and go when the
// signal is back, oldest first, each saying how old it is. A patrol that was on keeps going this long without
// the API, so a dead spot in the field still gets scanned.
constexpr size_t BACKLOG_FRAMES = 64;
constexpr size_t BACKLOG_BYTES = 2500u * 1024u;
constexpr uint32_t OFFLINE_PATROL_MS = 15u * 60u * 1000u;
constexpr uint32_t BACKLOG_MAX_AGE_MS = 24u * 3600u * 1000u;  // the API refuses older
constexpr uint32_t DRAIN_GAP_MS = 300;
// After a failed backlog upload (429, 5xx, dropped connection) wait 4 s, 8 s, 16 s ... up to a minute, and give a
// frame up after 8 tries so one the server keeps refusing doesn't hold back the rest for a day.
constexpr uint8_t DRAIN_MAX_TRIES = 8;
constexpr uint32_t DRAIN_BACKOFF_MAX_MS = 60000;
// PSRAM also holds the camera's frame buffers (an HD RGB565 buffer on a GC2145 is 1.8 MB), the live view and
// the software JPEG encoder. The backlog takes only what is left after this much.
constexpr size_t BACKLOG_PSRAM_RESERVE = 768u * 1024u;

Preferences prefs;
WiFiClientSecure tls;
// One long-lived client: in esp32 core 2.0.x ~HTTPClient() calls stop() on the shared TLS client, so a
// per-request HTTPClient tore the connection down every time and each request paid a fresh 4-8 s handshake.
HTTPClient http;
String apiBase;
String deviceToken;
String lastHandledRequest;
uint32_t lastPollMs = 0;
uint32_t lastCaptureMs = 0;
uint32_t wifiDownSinceMs = 0;
bool resetFlagCleared = false;
bool authRejected = false;
bool cameraReady = false;
CameraHealth cameraHealth;
uint32_t lastCameraTryMs = 0;
void* psramAlloc(size_t n) { return ps_malloc(n); }
OfflineQueue<BACKLOG_FRAMES> backlog(BACKLOG_BYTES, psramAlloc, free);
uint32_t lastStateOkMs = 0;  // last good /v1/device/state
bool patrolWasOn = false;
long patrolIntervalS = 10;
uint32_t lastDrainMs = 0;
uint32_t drainWaitMs = DRAIN_GAP_MS;
bool softJpeg = false;  // sensor has no JPEG encoder (e.g. GC2145): capture RGB565, encode on the ESP32
// Camera settings last applied (dashboard → Rover → Camera). 0 / false are the sensor's own defaults.
int appliedExposure = 0;
bool appliedMirror = false;
bool appliedFlip = false;

// ───────────────────────────── helpers ─────────────────────────────

void led(bool on) { digitalWrite(STATUS_LED, on ? LOW : HIGH); }

bool logPolls = false;  // 'v' on serial logs every check-in's time, not only the slow ones
// One user of the camera at a time: a capture (which keeps the sensor quiet through its upload), the live video,
// or a settings change.
SemaphoreHandle_t cameraLock;
volatile int liveViewers = 0;

void blink(int times, int onMs = 120, int offMs = 160) {
  for (int i = 0; i < times; ++i) {
    led(true);
    delay(onMs);
    led(false);
    delay(offMs);
  }
}

String maskedToken() {
  return deviceToken.length() > 8 ? deviceToken.substring(0, 8) + "…" : String("(none)");
}

String uuid4() {
  uint8_t b[16];
  esp_fill_random(b, sizeof b);
  b[6] = (b[6] & 0x0F) | 0x40;
  b[8] = (b[8] & 0x3F) | 0x80;
  char s[37];
  snprintf(s, sizeof s, "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
           b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7], b[8], b[9], b[10], b[11], b[12], b[13], b[14], b[15]);
  return String(s);
}

// Minimal readers for the API's fixed, flat JSON. Absent or null → empty / default.
int valueStart(const String& body, const char* key) {
  String k = String("\"") + key + "\":";
  int i = body.indexOf(k);
  if (i < 0) return -1;
  i += k.length();
  while (i < (int)body.length() && body[i] == ' ') ++i;
  return i;
}

String jsonString(const String& body, const char* key) {
  int i = valueStart(body, key);
  if (i < 0 || body[i] != '"') return "";
  int j = body.indexOf('"', i + 1);
  return j < 0 ? String("") : body.substring(i + 1, j);
}

bool jsonBool(const String& body, const char* key) {
  int i = valueStart(body, key);
  return i >= 0 && body.startsWith("true", i);
}

long jsonInt(const String& body, const char* key, long fallback) {
  int i = valueStart(body, key);
  if (i < 0) return fallback;
  const int digit = body[i] == '-' ? i + 1 : i;
  return isDigit(body[digit]) ? body.substring(i).toInt() : fallback;
}

// "YYYY-MM-DDTHH:MM:SSZ" → seconds since 1970 (UTC). -1 if unparseable.
long long isoToEpoch(const String& s) {
  int y, mo, d, h, mi, se;
  if (sscanf(s.c_str(), "%d-%d-%dT%d:%d:%d", &y, &mo, &d, &h, &mi, &se) != 6) return -1;
  y -= mo <= 2;
  const long era = (y >= 0 ? y : y - 399) / 400;
  const unsigned yoe = (unsigned)(y - era * 400);
  const unsigned doy = (153 * (mo + (mo > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  const long long days = era * 146097LL + (long long)doe - 719468;
  return days * 86400 + h * 3600 + mi * 60 + se;
}

// ───────────────────────────── config ─────────────────────────────

void loadConfig() {
  prefs.begin("agribot", true);
  apiBase = prefs.getString("api", "");
  deviceToken = prefs.getString("token", "");
  prefs.end();
}

bool doubleResetDetected() {
  prefs.begin("agribot", false);
  bool armed = prefs.getBool("rst_armed", false);
  prefs.putBool("rst_armed", true);
  prefs.end();
  return armed;
}

void disarmDoubleReset() {
  prefs.begin("agribot", false);
  prefs.putBool("rst_armed", false);
  prefs.end();
}

void runPortal() {
  Serial.println("[setup] opening portal: join Wi-Fi \"AgriBot-Setup\" and open 192.168.4.1");
  disarmDoubleReset();
  esp_task_wdt_delete(nullptr);  // the portal waits up to 5 minutes for a person (opened from serial "r" mid-run)
  WiFiManager wm;
  WiFiManagerParameter apiField("api", "API URL (https://<you>-agribot-api.hf.space)", apiBase.c_str(), 120);
  WiFiManagerParameter tokenField("token", "Device token (agb_…). Leave blank to keep the current one", "", 80);
  wm.addParameter(&apiField);
  wm.addParameter(&tokenField);
  wm.setConfigPortalTimeout(300);
  led(true);
  bool saved = wm.startConfigPortal("AgriBot-Setup");
  led(false);
  if (saved) {
    String api = String(apiField.getValue());
    api.trim();
    while (api.endsWith("/")) api.remove(api.length() - 1);
    String token = String(tokenField.getValue());
    token.trim();
    prefs.begin("agribot", false);
    if (api.length()) prefs.putString("api", api);
    if (token.length()) prefs.putString("token", token);
    prefs.end();
    Serial.println("[setup] saved");
  }
  ESP.restart();
}

// ───────────────────────────── camera ─────────────────────────────

// True when the sensor delivers a complete raw frame at the current size (short or missing frames mean it can't keep up).
bool grabsFullFrame() {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) return false;
  const bool full = fb->len >= (size_t)fb->width * fb->height * 2 * 9 / 10;
  esp_camera_fb_return(fb);
  return full;
}

// The double-reset window is 3 s from boot. Close it from wherever setup happens to be by then.
void closeResetWindowIfDue() {
  if (!resetFlagCleared && millis() > DOUBLE_RESET_WINDOW_MS) {
    disarmDoubleReset();
    resetFlagCleared = true;
  }
}

bool startCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM;
  c.pin_d1 = Y3_GPIO_NUM;
  c.pin_d2 = Y4_GPIO_NUM;
  c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM;
  c.pin_d5 = Y7_GPIO_NUM;
  c.pin_d6 = Y8_GPIO_NUM;
  c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM;
  c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM;
  c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM;
  c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM;
  c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_VGA;  // 640x480
  c.jpeg_quality = 12;
  c.fb_count = 2;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;

  if (!psramFound()) {
    Serial.println("[camera] no PSRAM — select the AI Thinker ESP32-CAM board with PSRAM enabled");
    return false;
  }
  esp_err_t err = esp_camera_init(&c);
  if (err == ESP_ERR_NOT_SUPPORTED) {
    // Cheaper AI-Thinker boards ship a GC2145, which has no JPEG encoder. Capture raw and encode here.
    esp_camera_deinit();
    c.pixel_format = PIXFORMAT_RGB565;
    c.fb_count = 1;
    c.xclk_freq_hz = 10000000;  // raw RGB565 at 20 MHz overflows the DMA (cam_hal: EV-EOF-OVF)
    // GRAB_LATEST streams raw frames into PSRAM non-stop; at 1280x720 that starved Wi-Fi/TLS (18 s handshakes,
    // failed uploads). WHEN_EMPTY fills one frame and stops until it's taken; capture drops it and takes a fresh one.
    c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
    // A whole plant needs pixels: take the largest size that actually delivers a full frame.
    const framesize_t sizes[] = {FRAMESIZE_HD, FRAMESIZE_SVGA, FRAMESIZE_VGA};
    for (framesize_t size : sizes) {
      closeResetWindowIfDue();
      c.frame_size = size;
      err = esp_camera_init(&c);
      if (err == ESP_OK && grabsFullFrame()) break;
      Serial.printf("[camera] frame size %d unusable (0x%x), trying smaller\n", (int)size, err);
      if (err == ESP_OK) esp_camera_deinit();
      err = ESP_FAIL;
    }
    softJpeg = err == ESP_OK;
  }
  if (err != ESP_OK) {
    Serial.printf("[camera] init failed 0x%x\n", err);
    return false;
  }
  sensor_t* s = esp_camera_sensor_get();
  // Not every sensor driver implements every control.
  if (s->set_whitebal) s->set_whitebal(s, 1);
  if (s->set_awb_gain) s->set_awb_gain(s, 1);
  if (s->set_exposure_ctrl) s->set_exposure_ctrl(s, 1);
  if (s->set_gain_ctrl) s->set_gain_ctrl(s, 1);
  // Let auto white balance settle: the first frames carry the OV2640's yellow-green tint.
  unsigned width = 0, height = 0;
  for (int i = 0; i < 5; ++i) {
    camera_fb_t* fb = esp_camera_fb_get();
    if (fb) {
      width = fb->width;
      height = fb->height;
      esp_camera_fb_return(fb);
    }
    delay(100);
  }
  Serial.printf("[camera] ready %ux%u, sensor 0x%x, %s\n", width, height, s->id.PID, softJpeg ? "JPEG encoded in software" : "hardware JPEG");
  // A (re)started sensor is back at its defaults; the next check-in re-applies the dashboard's settings.
  appliedExposure = 0;
  appliedMirror = false;
  appliedFlip = false;
  cameraRun(false);  // quiet until the first capture
  return true;
}

// esp32-camera's own pause/resume (cam_hal.c; exported, but not in its public header). Stop turns off the frame
// interrupt and DMA on the ESP32; the sensor keeps running, so its auto-exposure stays settled.
extern "C" void cam_stop(void);
extern "C" void cam_start(void);

// A running sensor wrecks this board's Wi-Fi. Measured back to back (38 KB upload): 4.3-16 s with the sensor
// running, 1.0-1.5 s with only its 10 MHz clock paused, 0.95-1.4 s with the camera shut down. Pausing the
// driver's DMA alone didn't help, and switching the GC2145's outputs off (0xf2) caused an interrupt storm. So
// between captures the sensor clock is paused (it keeps its registers) and the driver takes no frames.
constexpr ledc_timer_t CAM_LEDC_TIMER = LEDC_TIMER_0;  // esp32-camera drives it in low-speed mode (xclk.c)

void sensorClock(bool on) {
  if (on) ledc_timer_resume(LEDC_LOW_SPEED_MODE, CAM_LEDC_TIMER);
  else ledc_timer_pause(LEDC_LOW_SPEED_MODE, CAM_LEDC_TIMER);
}

void cameraRun(bool on) {
  if (on) {
    sensorClock(true);
    cam_start();
  } else {
    cam_stop();
    sensorClock(false);
  }
}

// The GC2145 driver has no exposure setter. Its auto-exposure aims at a brightness target on register page 1
// (0x13, default 0x40) inside a low/high limit (0x23 = 0x20, 0x15 = 0x50); move all three by the same amount.
void setGc2145Exposure(sensor_t* s, int level) {
  const int target = 0x40 + 12 * level;  // -2..+2 → 0x28..0x58
  s->set_reg(s, 0xfe, 0xff, 0x01);       // page 1 (set_reg doesn't select the page itself)
  s->set_reg(s, 0x13, 0xff, target);
  s->set_reg(s, 0x23, 0xff, target - 0x20);
  s->set_reg(s, 0x15, 0xff, target + 0x10);
  const int readBack = s->get_reg(s, 0x13, 0xff);
  s->set_reg(s, 0xfe, 0xff, 0x00);  // back to page 0, which the driver's own writes assume
  Serial.printf("[camera] AEC target 0x%02x, sensor reads 0x%02x\n", target, readBack);
}

// Applies only what changed, so the 2 s check-in costs nothing when the settings are unchanged.
void applyCameraSettings(int exposure, bool mirror, bool flip) {
  if (!cameraReady) return;
  exposure = constrain(exposure, -2, 2);
  if (exposure == appliedExposure && mirror == appliedMirror && flip == appliedFlip) return;
  xSemaphoreTake(cameraLock, portMAX_DELAY);
  sensor_t* s = esp_camera_sensor_get();
  sensorClock(true);  // the sensor's register interface runs off its clock
  if (exposure != appliedExposure) {
    if (s->id.PID == GC2145_PID) setGc2145Exposure(s, exposure);
    else if (s->set_ae_level) s->set_ae_level(s, exposure);  // OV2640 and friends
    appliedExposure = exposure;
    Serial.printf("[camera] exposure %+d\n", exposure);
  }
  if (mirror != appliedMirror) {
    s->set_hmirror(s, mirror);
    appliedMirror = mirror;
    Serial.printf("[camera] mirror %s\n", mirror ? "on" : "off");
  }
  if (flip != appliedFlip) {
    s->set_vflip(s, flip);
    appliedFlip = flip;
    Serial.printf("[camera] flip %s\n", flip ? "on" : "off");
  }
  if (liveViewers == 0) sensorClock(false);
  xSemaphoreGive(cameraLock);
}

// Mean brightness 0-255 of an RGB565 frame from every 8th pixel of every 8th row: the number to tune exposure by.
int meanLuma(const camera_fb_t* fb) {
  uint32_t sum = 0, n = 0;
  for (size_t y = 0; y < fb->height; y += 8) {
    for (size_t x = 0; x < fb->width; x += 8) {
      const uint8_t* px = fb->buf + 2 * (y * fb->width + x);
      const uint16_t p = (px[0] << 8) | px[1];  // big-endian, as frame2jpg reads it
      const uint32_t r = (p >> 11) << 3, g = ((p >> 5) & 0x3f) << 2, b = (p & 0x1f) << 3;
      sum += (77 * r + 150 * g + 29 * b) >> 8;
      ++n;
    }
  }
  return n ? (int)(sum / n) : -1;
}

// ───────────────────────────── network ─────────────────────────────

bool beginRequest(HTTPClient& http, const String& path) {
  esp_task_wdt_reset();  // each request may take its whole timeout; the watchdog allows for that per request
  http.setReuse(true);
  http.setConnectTimeout(HTTP_TIMEOUT_MS);
  http.setTimeout(HTTP_TIMEOUT_MS);
  if (!http.begin(tls, apiBase + path)) return false;
  http.addHeader("X-Device-Token", deviceToken);
  http.setUserAgent("AgriBot-CAM/2");
  return true;
}

int postJpeg(const uint8_t* buf, size_t len, const String& captureId, const char* trigger, uint32_t ageMs = 0) {
  if (!beginRequest(http, "/v1/captures")) return -1;
  http.addHeader("Content-Type", "image/jpeg");
  http.addHeader("X-Capture-Id", captureId);
  http.addHeader("X-Trigger", trigger);
  if (ageMs) http.addHeader("X-Capture-Age-Ms", String(ageMs));  // a frame from the offline backlog
  const bool reused = tls.connected();
  const uint32_t started = millis();
  int code = http.POST(const_cast<uint8_t*>(buf), len);  // sent straight from the frame buffer
  const uint32_t tookMs = millis() - started;
  if (code > 0) Serial.printf("[upload] %d in %u ms (%s) %s\n", code, tookMs, reused ? "reused TLS" : "new TLS", http.getString().c_str());
  else Serial.printf("[upload] error %s after %u ms\n", http.errorToString(code).c_str(), tookMs);
  http.end();
  return code;
}

// Called with cameraLock held. Restarting the sensor fixes most "no frame" runs (a hot sensor, a brief brownout).
void restartCamera() {
  Serial.println("[camera] restarting the sensor");
  esp_camera_deinit();
  cameraReady = startCamera();
  lastCameraTryMs = millis();
}

void captureAndUploadNow(const char* trigger) {
  if (!cameraReady && cameraRetryDue(millis(), lastCameraTryMs, false)) restartCamera();  // a reseated cable comes back
  if (!cameraReady) {
    Serial.println("[capture] camera not ready (see the [camera] line at boot)");
    blink(3);
    return;
  }
  const uint32_t started = millis();
  cameraRun(true);
  // The first frame after resuming can be cut short, and auto-exposure only adapts while the sensor runs, so a
  // new spot (or the first shot after boot) needs a few frames: take them until the brightness holds steady.
  camera_fb_t* fb = nullptr;
  int frames = 0, luma = -1;
  for (int previous = -1000; frames < MAX_SETTLE_FRAMES; previous = luma) {
    if (fb) esp_camera_fb_return(fb);
    fb = esp_camera_fb_get();
    ++frames;
    if (!fb) break;
    luma = softJpeg ? meanLuma(fb) : -1;
    if (frames >= 2 && (softJpeg ? abs(luma - previous) <= SETTLED_LUMA_STEP : frames >= 3)) break;
  }
  cameraRun(false);  // quiet radio for the encode and upload
  const CameraAction health = cameraHealth.onCapture(fb != nullptr);
  if (!fb) {
    Serial.println("[capture] no frame");
    blink(3);
    if (health == CameraAction::RestartCamera) restartCamera();
    if (health == CameraAction::Reboot) {
      Serial.println("[camera] still no pictures after restarts: rebooting the board");
      delay(100);
      ESP.restart();
    }
    return;
  }
  lastCaptureMs = millis();
  const uint32_t grabMs = lastCaptureMs - started;
  const uint8_t* jpeg = fb->buf;
  size_t jpegLen = fb->len;
  uint8_t* encoded = nullptr;  // owned here when the sensor needed software encoding
  if (softJpeg) {
    const bool ok = frame2jpg(fb, SOFT_JPEG_QUALITY, &encoded, &jpegLen);
    esp_camera_fb_return(fb);  // the raw frame is no longer needed
    fb = nullptr;
    if (!ok) {
      Serial.println("[capture] JPEG encode failed");
      blink(3);
      return;
    }
    jpeg = encoded;
  }
  const String id = uuid4();
  Serial.printf("[capture] %s %u bytes (%s), %d frames in %u ms, encode %u ms, luma %d, exposure %+d\n", id.c_str(),
                jpegLen, trigger, frames, grabMs, (uint32_t)(millis() - lastCaptureMs), luma, appliedExposure);
  int code = -1;
  // No signal: don't spend a minute on timeouts, keep the frame for later.
  for (int attempt = 0; attempt < UPLOAD_ATTEMPTS && WiFi.status() == WL_CONNECTED; ++attempt) {
    code = postJpeg(jpeg, jpegLen, id, trigger);
    if (code == 200 || code == 201) break;
    if (code == 401 || code == 403) {
      authRejected = true;
      break;
    }
    if (code >= 400 && code < 500 && code != 429) break;  // a retry won't fix a bad request
    delay(1000u << attempt);                               // 1 s, 2 s, 4 s
  }
  // Network trouble (no answer, busy, server error): keep it. A 4xx won't get better by waiting.
  const bool keep = !authRejected && (code < 0 || code == 429 || code >= 500);
  if (keep) {
    const bool kept = backlog.push(jpeg, jpegLen, id.c_str(), trigger, lastCaptureMs);
    Serial.printf("[backlog] %s %s: %u frames, %u KB, %u dropped\n", id.c_str(), kept ? "kept" : "NOT kept",
                  (unsigned)backlog.size(), (unsigned)(backlog.bytes() / 1024), (unsigned)backlog.dropped());
  }
  if (fb) esp_camera_fb_return(fb);
  free(encoded);
  if (code == 200 || code == 201) blink(1, 200);
  else if (authRejected) blink(2, 600, 300);
  else blink(3);
}

void captureAndUpload(const char* trigger) {
  xSemaphoreTake(cameraLock, portMAX_DELAY);  // the live video waits: a running sensor would slow this upload
  captureAndUploadNow(trigger);
  xSemaphoreGive(cameraLock);
}

void pollState() {
  if (!beginRequest(http, "/v1/device/state")) return;
  http.addHeader("X-Local-IP", WiFi.localIP().toString());  // lets the dashboard link the live video
  const bool reused = tls.connected();
  const uint32_t started = millis();
  int code = http.GET();
  String body = code > 0 ? http.getString() : String("");
  http.end();
  const uint32_t tookMs = millis() - started;
  if (tookMs > 1500 || logPolls) {
    Serial.printf("[state] %spoll %u ms (%s)\n", tookMs > 1500 ? "slow " : "", tookMs, reused ? "reused TLS" : "new TLS");
  }
  if (code == 401 || code == 403) {
    if (!authRejected) Serial.println("[state] token rejected — run the portal (double reset) and paste a new token");
    authRejected = true;
    blink(2, 600, 300);
    return;
  }
  if (code != 200) {
    Serial.printf("[state] HTTP %d\n", code);
    return;
  }
  authRejected = false;
  lastStateOkMs = millis();
  if (valueStart(body, "cam_exposure") >= 0) {  // older APIs don't send camera settings
    applyCameraSettings(jsonInt(body, "cam_exposure", 0), jsonBool(body, "cam_hmirror"), jsonBool(body, "cam_vflip"));
  }

  const String requested = jsonString(body, "capture_requested_at");
  const long long serverNow = isoToEpoch(jsonString(body, "server_time"));
  if (requested.length() && requested != lastHandledRequest) {
    lastHandledRequest = requested;  // act once per request, success or not
    const long long age = serverNow - isoToEpoch(requested);
    if (age >= 0 && age <= STALE_REQUEST_S) captureAndUpload("manual");
    else Serial.printf("[state] ignoring request %llds old\n", age);
    return;
  }
  patrolWasOn = jsonBool(body, "patrol_on");
  if (patrolWasOn) {
    const long interval = jsonInt(body, "patrol_interval_s", 10);
    patrolIntervalS = interval;
    if (millis() - lastCaptureMs >= (uint32_t)interval * 1000u) captureAndUpload("patrol");
  }
}

// Signal lost mid-patrol: keep photographing on the last interval for a while; the frames wait in the backlog.
void offlinePatrol() {
  const bool apiLost = WiFi.status() != WL_CONNECTED || millis() - lastStateOkMs > 3 * POLL_MS + HTTP_TIMEOUT_MS;
  if (!apiLost || !patrolWasOn || authRejected || millis() - lastStateOkMs > OFFLINE_PATROL_MS) return;
  if (millis() - lastCaptureMs >= (uint32_t)patrolIntervalS * 1000u) captureAndUpload("patrol");
}

// One backlog frame per call, oldest first, while the API answers.
void drainBacklog() {
  if (backlog.empty() || authRejected || WiFi.status() != WL_CONNECTED || millis() - lastDrainMs < drainWaitMs) return;
  // Only while check-ins are getting through: an unreachable API would block every try for the HTTP timeout,
  // and the patrol and check-ins with it.
  if (millis() - lastStateOkMs > 3 * POLL_MS) return;
  lastDrainMs = millis();
  const QueuedFrame* f = backlog.front();
  const uint32_t age = OfflineQueue<BACKLOG_FRAMES>::ageMs(*f, millis());
  if (age > BACKLOG_MAX_AGE_MS) {
    backlog.pop();
    return;
  }
  const int code = postJpeg(f->data, f->len, String(f->id), f->trigger, age ? age : 1);
  if (code == 401 || code == 403) {
    authRejected = true;
    return;
  }
  // Sent, or refused for good (4xx other than 429): either way it leaves.
  if (code == 200 || code == 201 || (code >= 400 && code < 500 && code != 429)) {
    backlog.pop();
    drainWaitMs = DRAIN_GAP_MS;
    Serial.printf("[backlog] sent one (%d), %u left\n", code, (unsigned)backlog.size());
    return;
  }
  const uint8_t tries = backlog.failFront();
  if (tries >= DRAIN_MAX_TRIES) {
    backlog.pop();
    drainWaitMs = DRAIN_GAP_MS;
    Serial.printf("[backlog] gave up on one after %u tries (%d), %u left\n", (unsigned)tries, code,
                  (unsigned)backlog.size());
    return;
  }
  const uint32_t wait = 2000u << tries;
  drainWaitMs = wait < DRAIN_BACKOFF_MAX_MS ? wait : DRAIN_BACKOFF_MAX_MS;
  Serial.printf("[backlog] upload failed (%d), try %u, next in %u s\n", code, (unsigned)tries,
                (unsigned)(drainWaitMs / 1000));
}

void watchWifi() {
  if (WiFi.status() == WL_CONNECTED) {
    wifiDownSinceMs = 0;
    return;
  }
  if (wifiDownSinceMs == 0) {
    wifiDownSinceMs = millis();
    Serial.println("[wifi] lost — reconnecting");
  } else {
    const uint32_t down = millis() - wifiDownSinceMs;
    // A reboot wipes PSRAM, so held frames and an offline patrol wait it out; after that a stuck Wi-Fi stack is
    // worse than losing them.
    const bool holding = !backlog.empty() || (patrolWasOn && millis() - lastStateOkMs <= OFFLINE_PATROL_MS);
    if (down > WIFI_REBOOT_MS && (!holding || down > OFFLINE_PATROL_MS + WIFI_REBOOT_MS)) {
      Serial.printf("[wifi] down %u s — rebooting (%u held frames lost)\n", (unsigned)(down / 1000),
                    (unsigned)backlog.size());
      ESP.restart();
    }
  }
}

void handleSerial() {
  if (!Serial.available()) return;
  const int c = Serial.read();
  switch (c) {
    case 'c':
      captureAndUpload("manual");
      break;
    case 'p':
      Serial.printf("api=%s token=%s wifi=%s ip=%s rssi=%d\n", apiBase.c_str(), maskedToken().c_str(),
                    WiFi.SSID().c_str(), WiFi.localIP().toString().c_str(), WiFi.RSSI());
      // TLS needs ~40 KB of contiguous internal RAM; the camera's DMA buffers compete for it.
      Serial.printf("heap internal free=%u largest=%u psram free=%u\n", heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
                    heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL), heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
      Serial.printf("camera exposure=%+d mirror=%d flip=%d\n", appliedExposure, appliedMirror, appliedFlip);
      break;
    case 'v':
      logPolls = !logPolls;
      break;
    case '+':  // bench only: the next check-in restores the dashboard's value
    case '-':
      applyCameraSettings(appliedExposure + (c == '+' ? 1 : -1), appliedMirror, appliedFlip);
      break;
    case 'r':
      prefs.begin("agribot", false);
      prefs.clear();
      prefs.end();
      WiFi.disconnect(true, true);
      runPortal();
      break;
  }
}

// ───────────────────────────── main ─────────────────────────────

// ───────────────────────────── live video ─────────────────────────────
// For devices on the same hotspot: port 80 serves a page, port 81 the stream (multipart JPEG). Each frame is the
// 1280x720 capture frame sampled down 4x to 320x180, so it runs at the sensor's HD frame rate (about 2 a second).
// A capture takes the camera over and the video freezes until its upload is done; when the last viewer leaves,
// the sensor pauses again (a running sensor slows uploads).
constexpr int LIVE_SCALE = 4;
constexpr int LIVE_JPEG_QUALITY = 50;
uint8_t* liveFrame = nullptr;  // the scaled-down RGB565 frame, in PSRAM

const char LIVE_PAGE[] = R"html(<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>AgriBot live</title></head>
<body style="margin:0;background:#1d1a14;color:#f4ede1;font:15px system-ui,sans-serif;text-align:center">
<img id="v" alt="AgriBot live video" style="display:block;width:100%;max-width:960px;margin:0 auto;background:#000">
<p style="padding:0 16px">AgriBot live &middot; about 2 frames a second &middot; freezes for a few seconds while a photo is taken</p>
<script>document.getElementById('v').src = 'http://' + location.hostname + ':81/stream';</script>
</body></html>)html";

esp_err_t livePage(httpd_req_t* req) {
  httpd_resp_set_type(req, "text/html");
  return httpd_resp_send(req, LIVE_PAGE, HTTPD_RESP_USE_STRLEN);
}

// Every LIVE_SCALE-th pixel of a big-endian RGB565 frame, into liveFrame.
void scaleDown(const camera_fb_t* fb, int outW, int outH) {
  for (int y = 0; y < outH; ++y) {
    const uint8_t* row = fb->buf + 2 * (size_t)y * LIVE_SCALE * fb->width;
    uint8_t* out = liveFrame + 2 * (size_t)y * outW;
    for (int x = 0; x < outW; ++x) {
      out[2 * x] = row[2 * x * LIVE_SCALE];
      out[2 * x + 1] = row[2 * x * LIVE_SCALE + 1];
    }
  }
}

esp_err_t sendPart(httpd_req_t* req, const uint8_t* jpg, size_t len) {
  char head[96];
  const int n = snprintf(head, sizeof head, "\r\n--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n",
                         (unsigned)len);
  esp_err_t res = httpd_resp_send_chunk(req, head, n);
  if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char*)jpg, len);
  return res;
}

esp_err_t liveStream(httpd_req_t* req) {
  if (!cameraReady) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "camera not ready");
  httpd_resp_set_type(req, "multipart/x-mixed-replace;boundary=frame");
  ++liveViewers;
  Serial.println("[live] viewer connected");
  const uint32_t started = millis();
  uint32_t frames = 0;
  esp_err_t res = ESP_OK;
  while (res == ESP_OK) {
    if (xSemaphoreTake(cameraLock, pdMS_TO_TICKS(1000)) != pdTRUE) continue;  // a capture has the camera
    cameraRun(true);
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) {
      xSemaphoreGive(cameraLock);
      delay(100);
      continue;
    }
    if (softJpeg) {
      const int w = fb->width / LIVE_SCALE, h = fb->height / LIVE_SCALE;
      if (!liveFrame) liveFrame = (uint8_t*)ps_malloc((size_t)w * h * 2);  // sized for the largest frame (startup)
      if (liveFrame) scaleDown(fb, w, h);
      esp_camera_fb_return(fb);
      xSemaphoreGive(cameraLock);  // encode and send without holding up a capture
      uint8_t* jpg = nullptr;
      size_t len = 0;
      if (liveFrame && fmt2jpg(liveFrame, (size_t)w * h * 2, w, h, PIXFORMAT_RGB565, LIVE_JPEG_QUALITY, &jpg, &len)) {
        res = sendPart(req, jpg, len);
        if (res == ESP_OK) ++frames;
      }
      free(jpg);
    } else {  // the sensor makes its own JPEGs: send them as they are
      res = sendPart(req, fb->buf, fb->len);
      if (res == ESP_OK) ++frames;
      esp_camera_fb_return(fb);
      xSemaphoreGive(cameraLock);
    }
  }
  xSemaphoreTake(cameraLock, portMAX_DELAY);
  if (--liveViewers == 0) cameraRun(false);
  xSemaphoreGive(cameraLock);
  const float secs = (millis() - started) / 1000.0f;
  Serial.printf("[live] viewer left: %u frames in %.0f s (%.1f a second)\n", frames, secs, secs > 0 ? frames / secs : 0);
  return res;
}

void startLiveServers() {
  httpd_config_t pageConfig = HTTPD_DEFAULT_CONFIG();
  pageConfig.server_port = 80;
  pageConfig.ctrl_port = 32768;
  pageConfig.max_open_sockets = 2;
  pageConfig.lru_purge_enable = true;
  httpd_uri_t page = {};
  page.uri = "/";
  page.method = HTTP_GET;
  page.handler = livePage;
  httpd_handle_t pageServer = nullptr;
  if (httpd_start(&pageServer, &pageConfig) == ESP_OK) httpd_register_uri_handler(pageServer, &page);

  httpd_config_t streamConfig = HTTPD_DEFAULT_CONFIG();
  streamConfig.server_port = 81;
  streamConfig.ctrl_port = 32769;
  streamConfig.max_open_sockets = 2;  // one viewer at a time; a second waits until the first leaves
  streamConfig.lru_purge_enable = true;
  streamConfig.stack_size = 8192;  // the JPEG encoder
  httpd_uri_t stream = {};
  stream.uri = "/stream";
  stream.method = HTTP_GET;
  stream.handler = liveStream;
  httpd_handle_t streamServer = nullptr;
  if (httpd_start(&streamServer, &streamConfig) == ESP_OK) httpd_register_uri_handler(streamServer, &stream);
  Serial.printf("[live] video at http://%s/ for devices on this hotspot\n", WiFi.localIP().toString().c_str());
}

BootCause bootCause() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON:
    case ESP_RST_EXT: return BootCause::PowerOnOrButton;  // the AI-Thinker RST button reads as power-on
    case ESP_RST_BROWNOUT: return BootCause::Brownout;
    case ESP_RST_PANIC: return BootCause::Crash;
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT: return BootCause::Watchdog;
    case ESP_RST_SW: return BootCause::Software;
    default: return BootCause::Other;
  }
}

const char* bootCauseName(BootCause c) {
  switch (c) {
    case BootCause::PowerOnOrButton: return "power on or RST";
    case BootCause::Brownout: return "BROWNOUT: the battery sagged, check it and the wiring";
    case BootCause::Crash: return "CRASH";
    case BootCause::Watchdog: return "WATCHDOG: loop stalled";
    case BootCause::Software: return "restart";
    default: return "other";
  }
}

// Restart the board if loop() stalls. Arduino-ESP32 3.x (ESP-IDF 5) and 2.x (ESP-IDF 4) set this up differently.
void startLoopWatchdog() {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  esp_task_wdt_config_t cfg = {};
  cfg.timeout_ms = LOOP_WATCHDOG_S * 1000;
  cfg.idle_core_mask = 0;  // watch loop() only: the live-video task may keep a core busy for a while
  cfg.trigger_panic = true;
  if (esp_task_wdt_reconfigure(&cfg) != ESP_OK) esp_task_wdt_init(&cfg);
#else
  esp_task_wdt_init(LOOP_WATCHDOG_S, true);  // reconfigures the watchdog the core already started
#endif
  esp_task_wdt_add(nullptr);
  Serial.printf("[boot] watchdog on: restart if the main loop stalls for %u s\n", (unsigned)LOOP_WATCHDOG_S);
}

void setup() {
  Serial.begin(115200);
  pinMode(STATUS_LED, OUTPUT);
  led(false);
  Serial.println("\n[boot] AgriBot camera v2");

  const BootCause cause = bootCause();
  Serial.printf("[boot] started by %s\n", bootCauseName(cause));
  const bool doubleReset = opensPortalOnBoot(cause, doubleResetDetected());
  loadConfig();
  if (doubleReset || apiBase.isEmpty() || deviceToken.isEmpty()) runPortal();  // restarts

  cameraLock = xSemaphoreCreateMutex();
  cameraReady = startCamera();
  lastCameraTryMs = millis();
  const size_t freePsram = ESP.getFreePsram();
  const size_t room = freePsram > BACKLOG_PSRAM_RESERVE ? freePsram - BACKLOG_PSRAM_RESERVE : 0;
  backlog.setMaxBytes(room < BACKLOG_BYTES ? room : BACKLOG_BYTES);
  Serial.printf("[backlog] room for %u KB (%u KB PSRAM free after the camera)\n",
                (unsigned)(backlog.maxBytes() / 1024), (unsigned)(freePsram / 1024));
  closeResetWindowIfDue();
  tls.setCACert(API_ROOT_CAS);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  // Radio always awake. Modem sleep was tried for heat (2026-10-31): check-ins were unchanged, but uploads on
  // the phone hotspot went from 3-12 s to 15-42 s (some failed), even with sleep switched off around each
  // request. A 15 dBm transmit cap didn't help either. Heat is handled physically (airflow), not here.
  WiFi.setSleep(false);
  WiFi.begin();  // credentials saved by the portal
  const uint32_t started = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - started < 20000) {
    blink(1, 60, 60);
    // A second reset while still connecting (power blip, USB serial opening) must not open the portal.
    closeResetWindowIfDue();
  }
  Serial.printf("[wifi] %s %s\n", WiFi.status() == WL_CONNECTED ? "connected" : "not yet connected",
                WiFi.localIP().toString().c_str());
  startLiveServers();
  startLoopWatchdog();
}

void loop() {
  esp_task_wdt_reset();
  closeResetWindowIfDue();
  handleSerial();
  watchWifi();
  const uint32_t interval = authRejected ? AUTH_BACKOFF_MS : POLL_MS;
  if (WiFi.status() == WL_CONNECTED && millis() - lastPollMs >= interval) {
    lastPollMs = millis();
    pollState();
  }
  offlinePatrol();
  drainBacklog();
  delay(20);
}
