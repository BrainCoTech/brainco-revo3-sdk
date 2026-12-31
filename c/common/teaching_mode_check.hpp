#pragma once

#include <revo3/revo3.hpp>
#include <iostream>
#include <mutex>

namespace revo3_example {
inline bool teaching_mode_blocks_motion(const revo3::DeviceConfig &config) {
  if (config.teaching_mode_available) return config.teaching_mode_enabled;

  // A replay can check the same hand repeatedly.
  static std::once_flag warning;
  std::call_once(warning, [] {
    std::cerr << "Teaching mode status is unavailable. Confirm manually that teaching mode is off before moving.\n";
  });
  return false;
}
}  // namespace revo3_example
