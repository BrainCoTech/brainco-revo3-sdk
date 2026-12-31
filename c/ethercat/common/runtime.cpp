#include "revo3_ethercat.hpp"

#include <cerrno>
#include <chrono>
#include <cstring>
#include <thread>
#include <time.h>

#ifdef __linux__
#include <sched.h>
#include <sys/mman.h>
#endif

namespace revo3::ethercat {

const PdoLayout &default_pdo_layout() {
  static constexpr PdoLayout layout = default_pdo_layout_value();
  static_assert(is_valid_pdo_layout(layout), "Invalid default PDO layout");
  return layout;
}

std::uint64_t monotonic_time_ns() {
#ifdef __linux__
  timespec now{};
  clock_gettime(CLOCK_MONOTONIC, &now);
  return static_cast<std::uint64_t>(now.tv_sec) * 1000000000ULL + now.tv_nsec;
#else
  return std::chrono::duration_cast<std::chrono::nanoseconds>(
             std::chrono::steady_clock::now().time_since_epoch()).count();
#endif
}

void sleep_until_monotonic_ns(std::uint64_t target_time_ns) {
#ifdef __linux__
  constexpr std::uint64_t kNanosecondsPerSecond = 1'000'000'000ULL;
  timespec target{};
  target.tv_sec = static_cast<time_t>(target_time_ns / kNanosecondsPerSecond);
  target.tv_nsec = static_cast<long>(target_time_ns % kNanosecondsPerSecond);
  while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, nullptr) ==
         EINTR) {
  }
#else
  const std::uint64_t now_ns = monotonic_time_ns();
  if (target_time_ns > now_ns) {
    std::this_thread::sleep_for(
        std::chrono::nanoseconds(target_time_ns - now_ns));
  }
#endif
}

bool enable_realtime(int priority, std::string *error) {
#ifdef __linux__
  const int min_priority = sched_get_priority_min(SCHED_FIFO);
  const int max_priority = sched_get_priority_max(SCHED_FIFO);
  if (priority < min_priority || priority > max_priority) {
    if (error != nullptr) {
      *error = "realtime priority must be in the range " +
               std::to_string(min_priority) + ".." +
               std::to_string(max_priority);
    }
    return false;
  }
  if (mlockall(MCL_CURRENT | MCL_FUTURE) != 0) {
    if (error != nullptr) {
      *error = std::string("mlockall failed: ") + std::strerror(errno);
    }
    return false;
  }
  sched_param param{};
  param.sched_priority = priority;
  if (sched_setscheduler(0, SCHED_FIFO, &param) != 0) {
    if (error != nullptr) {
      *error = std::string("sched_setscheduler failed: ") +
               std::strerror(errno);
    }
    return false;
  }
  return true;
#else
  (void)priority;
  if (error != nullptr) {
    *error = "realtime scheduling is only supported on Linux";
  }
  return false;
#endif
}

} // namespace revo3::ethercat
