// Host test for agribot_camera/offline_queue.h:  make -C firmware/camera/tests
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "../agribot_camera/offline_queue.h"

static int live = 0;  // allocations not yet released
static int failAllocs = 0;  // the next N allocations fail, like a PSRAM the camera has filled
static void* testAlloc(size_t n) {
  if (failAllocs > 0) { --failAllocs; return nullptr; }
  ++live;
  return malloc(n);
}
static void testRelease(void* p) { if (p) { --live; free(p); } }

static uint8_t buf[1000];

int main() {
  memset(buf, 7, sizeof buf);
  {
    OfflineQueue<3> q(1000, testAlloc, testRelease);
    assert(q.empty() && q.front() == nullptr);
    assert(q.push(buf, 100, "aaaaaaaa-0000-4000-8000-000000000001", "patrol", 1000));
    assert(q.push(buf, 100, "aaaaaaaa-0000-4000-8000-000000000002", "manual", 2000));
    assert(q.size() == 2 && q.bytes() == 200);
    assert(strcmp(q.front()->id, "aaaaaaaa-0000-4000-8000-000000000001") == 0);  // oldest first
    assert(strcmp(q.front()->trigger, "patrol") == 0 && q.front()->data[0] == 7);
    assert(OfflineQueue<3>::ageMs(*q.front(), 7000) == 6000);

    // Full by count: the oldest is dropped.
    q.push(buf, 100, "id3", "patrol", 3000);
    q.push(buf, 100, "id4", "patrol", 4000);
    assert(q.size() == 3 && q.dropped() == 1);
    assert(strcmp(q.front()->id, "aaaaaaaa-0000-4000-8000-000000000002") == 0);

    // Full by bytes: drops as many as it takes (900 + the newest 100 fits the 1000 budget exactly).
    assert(q.push(buf, 900, "big", "patrol", 5000));
    assert(q.size() == 2 && q.bytes() == 1000 && q.dropped() == 3);
    assert(strcmp(q.front()->id, "id4") == 0);
    q.pop();

    // Too big for the budget: refused, queue unchanged.
    assert(!q.push(buf, 1001, "huge", "patrol", 6000));
    assert(q.size() == 1);
    // Out of memory: the oldest frame makes room for the newest.
    failAllocs = 1;
    assert(q.push(buf, 50, "oom", "patrol", 6000));
    assert(q.size() == 1 && q.dropped() == 4 && strcmp(q.front()->id, "oom") == 0);
    // Out of memory with nothing left to drop: refused.
    q.pop();
    failAllocs = 1;
    assert(!q.push(buf, 50, "oom2", "patrol", 6000) && q.empty());
    assert(!q.push(buf, 0, "empty", "patrol", 6000));

    // Failed uploads are counted on the front frame.
    assert(q.push(buf, 10, "retry", "patrol", 6000));
    assert(q.failFront() == 1 && q.failFront() == 2 && q.front()->tries == 2);

    // A smaller budget (what PSRAM really has free) drops the oldest frames until the rest fit.
    assert(q.push(buf, 400, "a", "patrol", 6000) && q.push(buf, 400, "b", "patrol", 6000));
    assert(q.size() == 3 && q.bytes() == 810);
    q.setMaxBytes(500);
    assert(q.size() == 1 && q.bytes() == 400 && strcmp(q.front()->id, "b") == 0 && q.maxBytes() == 500);
    assert(!q.push(buf, 501, "over", "patrol", 6000));
    q.setMaxBytes(1000);

    q.pop();
    assert(q.empty() && q.bytes() == 0);
    q.pop();  // popping empty is harmless

    // millis() wrap: taken just before, read just after.
    q.push(buf, 10, "wrap", "patrol", 0xFFFFFF00u);
    assert(OfflineQueue<3>::ageMs(*q.front(), 0x100u) == 0x200u);

    // Long ids are cut, never overflow.
    q.push(buf, 10, "0123456789012345678901234567890123456789", "patrolling", 1);
    q.pop();
    assert(strlen(q.front()->id) == 36 && strcmp(q.front()->trigger, "patroll") == 0);
  }
  assert(live == 0);  // the destructor released everything
  puts("offline_queue: all tests passed");
  return 0;
}
