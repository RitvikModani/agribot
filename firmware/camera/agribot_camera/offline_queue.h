// Frames the rover took while it couldn't reach the API, kept in PSRAM until it can.
//
// Plain C++ with no Arduino headers, so firmware/camera/tests can check it on a laptop (`make -C tests`).
// Each frame keeps its capture id (the API treats a repeat as the same capture) and the millis() it was taken
// at; the upload sends X-Capture-Age-Ms so the field map puts it where the rover was, not where it is now.
// When full, the oldest frame goes first: the newest rows are the ones still worth scanning again.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

struct QueuedFrame {
  uint8_t* data = nullptr;
  size_t len = 0;
  uint32_t takenMs = 0;
  char id[37] = {0};       // UUID text
  char trigger[8] = {0};   // "manual" or "patrol"
  uint8_t tries = 0;       // failed uploads so far
};

template <size_t N>
class OfflineQueue {
 public:
  using Alloc = void* (*)(size_t);
  using Release = void (*)(void*);

  OfflineQueue(size_t maxBytes, Alloc alloc, Release release) : maxBytes_(maxBytes), alloc_(alloc), release_(release) {}
  ~OfflineQueue() { clear(); }

  // Copies the JPEG. False when it can't be kept (bigger than the whole budget, or out of memory even with the
  // queue emptied).
  bool push(const uint8_t* jpeg, size_t len, const char* id, const char* trigger, uint32_t takenMs) {
    if (len == 0 || len > maxBytes_) return false;
    while (count_ > 0 && (count_ == N || bytes_ + len > maxBytes_)) dropOldest();
    uint8_t* copy = static_cast<uint8_t*>(alloc_(len));
    while (!copy && count_ > 0) {  // PSRAM is shared with the camera: make room from the oldest frames
      dropOldest();
      copy = static_cast<uint8_t*>(alloc_(len));
    }
    if (!copy) return false;
    memcpy(copy, jpeg, len);
    QueuedFrame& f = slots_[(head_ + count_) % N];
    f.data = copy;
    f.len = len;
    f.takenMs = takenMs;
    strncpy(f.id, id, sizeof f.id - 1);
    f.id[sizeof f.id - 1] = 0;
    strncpy(f.trigger, trigger, sizeof f.trigger - 1);
    f.trigger[sizeof f.trigger - 1] = 0;
    ++count_;
    bytes_ += len;
    return true;
  }

  const QueuedFrame* front() const { return count_ ? &slots_[head_] : nullptr; }

  // The front frame failed to upload again; returns how many times it has now.
  uint8_t failFront() {
    if (!count_) return 0;
    QueuedFrame& f = slots_[head_];
    if (f.tries < 255) ++f.tries;
    return f.tries;
  }

  // Change the byte budget (to what PSRAM really has free once the camera has its buffers); drops the oldest
  // frames until the rest fit.
  void setMaxBytes(size_t maxBytes) {
    maxBytes_ = maxBytes;
    while (count_ > 0 && bytes_ > maxBytes_) dropOldest();
  }
  size_t maxBytes() const { return maxBytes_; }

  void pop() {
    if (!count_) return;
    QueuedFrame& f = slots_[head_];
    release_(f.data);
    bytes_ -= f.len;
    f = QueuedFrame{};
    head_ = (head_ + 1) % N;
    --count_;
  }

  void clear() {
    while (count_) pop();
  }

  // millis() wraps every ~49 days; unsigned subtraction still gives the right age across the wrap.
  static uint32_t ageMs(const QueuedFrame& f, uint32_t nowMs) { return nowMs - f.takenMs; }

  size_t size() const { return count_; }
  size_t bytes() const { return bytes_; }
  uint32_t dropped() const { return dropped_; }
  bool empty() const { return count_ == 0; }

 private:
  void dropOldest() {
    pop();
    ++dropped_;
  }

  QueuedFrame slots_[N];
  size_t head_ = 0, count_ = 0, bytes_ = 0, maxBytes_;
  uint32_t dropped_ = 0;
  Alloc alloc_;
  Release release_;
};
