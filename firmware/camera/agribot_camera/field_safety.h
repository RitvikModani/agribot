// Field-safety decisions for the camera firmware, kept free of Arduino so they can be tested on a computer
// (firmware/camera/tests). The .ino maps the ESP32's own types onto these.
#pragma once
#include <cstdint>

// Why the board started. Only a person (RST button, or power switched off and on) counts toward "press RST twice".
enum class BootCause { PowerOnOrButton, Brownout, Crash, Watchdog, Software, Other };

// The setup portal stops the rover scanning for up to five minutes, so a sagging battery, a crash or a watchdog
// restart must never open it, even when it lands inside the double-reset window.
inline bool opensPortalOnBoot(BootCause cause, bool armedByLastBoot) {
  return armedByLastBoot && cause == BootCause::PowerOnOrButton;
}

enum class CameraAction { None, RestartCamera, Reboot };

// A loose ribbon cable or a hot sensor shows up as captures that return no picture. Restart the sensor after a
// short run of them; if restarts don't bring pictures back, reboot the whole board.
struct CameraHealth {
  static constexpr int NO_FRAME_LIMIT = 2;  // captures in a row with no picture before the sensor is restarted
  static constexpr int RESTART_LIMIT = 3;   // the third restart in a row becomes a reboot
  int noFrameStreak = 0;
  int restarts = 0;

  CameraAction onCapture(bool gotFrame) {
    if (gotFrame) {
      noFrameStreak = 0;
      restarts = 0;
      return CameraAction::None;
    }
    if (++noFrameStreak < NO_FRAME_LIMIT) return CameraAction::None;
    noFrameStreak = 0;
    if (++restarts >= RESTART_LIMIT) {
      restarts = 0;
      return CameraAction::Reboot;
    }
    return CameraAction::RestartCamera;
  }
};

// A camera that failed to start is tried again this often (a cable reseated by hand comes back without a reboot).
constexpr uint32_t CAMERA_RETRY_MS = 60000;

// Unsigned subtraction keeps this right when millis() wraps after 49 days.
inline bool cameraRetryDue(uint32_t nowMs, uint32_t lastTryMs, bool neverTried) {
  return neverTried || nowMs - lastTryMs >= CAMERA_RETRY_MS;
}
