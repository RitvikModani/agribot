// Host test for agribot_camera/field_safety.h:  make -C firmware/camera/tests
#include <cassert>
#include <cstdio>
#include "../agribot_camera/field_safety.h"

int main() {
  // The setup portal opens only for a person pressing RST twice (or power-cycling twice) within the window.
  assert(opensPortalOnBoot(BootCause::PowerOnOrButton, true));
  assert(!opensPortalOnBoot(BootCause::PowerOnOrButton, false));
  // A sagging battery, a crash or the watchdog restarting the board must never strand the rover in the portal.
  assert(!opensPortalOnBoot(BootCause::Brownout, true));
  assert(!opensPortalOnBoot(BootCause::Crash, true));
  assert(!opensPortalOnBoot(BootCause::Watchdog, true));
  assert(!opensPortalOnBoot(BootCause::Software, true));
  assert(!opensPortalOnBoot(BootCause::Other, true));

  {
    CameraHealth h;
    assert(h.onCapture(true) == CameraAction::None);
    assert(h.onCapture(false) == CameraAction::None);  // one lost frame happens: no action
    assert(h.onCapture(true) == CameraAction::None);   // and a good one clears it
    assert(h.onCapture(false) == CameraAction::None);
    assert(h.onCapture(false) == CameraAction::RestartCamera);  // two in a row: restart the sensor
  }
  {
    CameraHealth h;
    // Restarts that don't bring pictures back end in a full reboot, then the count starts again.
    int restarts = 0, reboots = 0;
    for (int i = 0; i < 2 * (CameraHealth::NO_FRAME_LIMIT * CameraHealth::RESTART_LIMIT); ++i) {
      const CameraAction a = h.onCapture(false);
      if (a == CameraAction::RestartCamera) ++restarts;
      if (a == CameraAction::Reboot) ++reboots;
    }
    assert(reboots >= 1);
    assert(restarts == reboots * (CameraHealth::RESTART_LIMIT - 1));
  }
  {
    CameraHealth h;
    h.onCapture(false);
    h.onCapture(false);  // restart 1
    assert(h.onCapture(true) == CameraAction::None);
    // A good frame after a restart means the restart worked: the restart count is forgiven too.
    for (int i = 0; i < CameraHealth::NO_FRAME_LIMIT * (CameraHealth::RESTART_LIMIT - 1); ++i)
      assert(h.onCapture(false) != CameraAction::Reboot);
  }
  {
    // A camera that never started is retried, but not on every 2 s check-in.
    assert(cameraRetryDue(0, 0, true));
    assert(!cameraRetryDue(1000, 0, false));
    assert(cameraRetryDue(CAMERA_RETRY_MS, 0, false));
    assert(cameraRetryDue(5, 0xFFFFFFF0u, false) == false);  // millis() wrapped: 21 ms since the last try
  }
  puts("field_safety: all tests passed");
  return 0;
}
