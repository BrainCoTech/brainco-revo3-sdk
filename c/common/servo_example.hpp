#pragma once

#include <algorithm>
#include <revo3/revo3.hpp>
#include "teaching_mode_check.hpp"
#include <chrono>
#include <cmath>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace servo_example {
struct Options {
  revo3::DiscoveryOptions device;
  int joint = 1;
  double offset = 0, duration = 1, rate = 50;
  bool run = false, cancel = false;
};

inline bool parse(int argc, char **argv, Options &opts, bool drag = false, bool concurrent = false) {
  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    if (arg == "--help" || arg == "-h") {
      std::printf("%s [--port PORT] [--protocol auto|modbus|canfd] [--slave-id ID] %s%s --run\n", argv[0],
                  concurrent ? "" : "[--joint ID] [--offset-deg DEG] ",
                  drag ? "[--cancel]" : "[--duration SEC] [--rate HZ]");
      return false;
    }
    if (arg == "--run" || arg == "--move") { opts.run = true; continue; }
    if (arg == "--cancel" && drag) { opts.cancel = true; continue; }
    if (!arg.empty() && arg[0] != '-' && opts.device.port.empty()) {
      opts.device.port = arg;
      continue;
    }
    if (++i >= argc) throw std::invalid_argument("Missing value for " + arg);
    const std::string value = argv[i];
    if (arg == "--port") { opts.device.port = value; continue; }
    if (arg == "--protocol") {
      if (value == "auto") opts.device.protocol = revo3::ProtocolType::Auto;
      else if (value == "modbus") opts.device.protocol = revo3::ProtocolType::Modbus;
      else if (value == "canfd") opts.device.protocol = revo3::ProtocolType::CanFd;
      else throw std::invalid_argument("Specify --protocol auto, modbus or canfd");
      continue;
    }
    std::size_t end;
    if (arg == "--slave-id") {
      const int id = std::stoi(value, &end, 0);
      if (id < 1 || id > 255) throw std::invalid_argument("Invalid slave ID");
      opts.device.slave_id = static_cast<std::uint8_t>(id);
    } else if (arg == "--duration" && !drag) opts.duration = std::stod(value, &end);
    else if (arg == "--rate" && !drag) opts.rate = std::stod(value, &end);
    else if (arg == "--joint" && !concurrent) opts.joint = std::stoi(value, &end);
    else if (arg == "--offset-deg" && !concurrent) opts.offset = std::stod(value, &end);
    else throw std::invalid_argument("Unknown argument " + arg);
    if (end != value.size()) throw std::invalid_argument("Invalid number");
  }
  if (!opts.run) throw std::invalid_argument("Check workspace and stop path before --run");
  if (!std::isfinite(opts.duration) || opts.duration <= 0 || !std::isfinite(opts.rate) || opts.rate <= 10)
    throw std::invalid_argument("Use positive duration and a period below the 100 ms Servo timeout");
  return true;
}

enum class PositionScope { All, Joint };

inline std::vector<float> checked_positions(revo3::Hand &hand, const Options &opts,
                                            PositionScope scope = PositionScope::All) {
  const auto layout = hand.joint_layout();
  if (!layout || layout->joint_count > REVO3_DEVICE_CONFIG_JOINT_COUNT ||
      opts.joint < 0 || opts.joint >= layout->joint_count)
    throw std::invalid_argument("Joint outside detected layout");
  const auto config = hand.config().snapshot();
  const auto health = hand.health().snapshot();
  if (config.software_stop_enabled || revo3_example::teaching_mode_blocks_motion(config) || health.system_state ||
      health.system_error_code || health.faulted_motor_count || health.safety_state >= 2)
    throw std::runtime_error("Check stop, teaching and fault flags");
  const auto state = hand.state().snapshot();
  const auto *pos = state.motors.positions_deg;
  const int first = scope == PositionScope::Joint ? opts.joint : 0;
  const int end = scope == PositionScope::Joint ? opts.joint + 1 : layout->joint_count;
  for (int i = first; i < end; ++i) {
    const auto low = config.joint_min_position_deg[i], high = config.joint_max_position_deg[i];
    const double target = pos[i] + (i == opts.joint ? opts.offset : 0);
    if (!(std::isfinite(low) && std::isfinite(high) && low <= pos[i] && pos[i] <= high &&
          low <= target && target <= high))
      throw std::runtime_error("Outside configured limits at J" + std::to_string(i));
  }
  return {pos, pos + layout->joint_count};
}

template <class Callback>
void schedule(const Options &opts, Callback send) {
  using Clock = std::chrono::steady_clock;
  using Seconds = std::chrono::duration<double>;
  const auto start = Clock::now();
  double slot = 0;
  for (;;) {
    const double elapsed = Seconds(Clock::now() - start).count();
    if (elapsed >= opts.duration || !send(elapsed / opts.duration)) break;
    slot = std::max(slot + 1, std::ceil(Seconds(Clock::now() - start).count() * opts.rate));
    std::this_thread::sleep_until(start + Seconds(std::min(opts.duration, slot / opts.rate)));
  }
}
}  // namespace servo_example
