#include <revo3/revo3.hpp>
#include "../common/teaching_mode_check.hpp"
#include <chrono>
#include <cmath>
#include <iostream>
#include <string>
#include <vector>

using namespace std::chrono_literals;

static void wait_for_motion(revo3::OperationHandle motion) {
  const auto result = motion.wait(5s);
  if (result == revo3::OperationState::Succeeded) return;
  if (result == revo3::OperationState::Running || result == revo3::OperationState::Pending)
    motion.cancel();
  throw std::runtime_error("Finger motion did not succeed");
}

int main(int argc, char **argv) try {
  revo3::DiscoveryOptions options;
  options.protocol = revo3::ProtocolType::Modbus;
  bool move = false;
  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    if (arg == "--move" || arg == "--run") move = true;
    else if ((arg == "--port" || arg == "-p") && i + 1 < argc) options.port = argv[++i];
    else if (arg == "--help") {
      std::cout << "finger_motion [--port PORT] --move (Modbus, index and 21-DOF thumb)\n";
      return 0;
    } else throw std::invalid_argument("Invalid option " + arg);
  }
  if (!move) throw std::invalid_argument("Check workspace and stop path before --move");
  revo3::Manager manager;
  auto hand = manager.connect_auto(options);
  const auto layout = hand.joint_layout();
  if (!layout || (layout->joint_count != 13 && layout->joint_count != 16 && layout->joint_count != 21))
    throw std::runtime_error("Expected 13, 16 or 21 joints");
  const auto config = hand.config().snapshot();
  const auto health = hand.health().snapshot();
  if (config.software_stop_enabled || revo3_example::teaching_mode_blocks_motion(config) || health.system_state ||
      health.system_error_code || health.faulted_motor_count ||
      (layout->joint_count != 21 && hand.motion().get_control_mode() != revo3::HandControlMode::Mit))
    throw std::runtime_error("Check health and control mode before moving");
  const auto state = hand.state().snapshot();
  auto check = [&](int start, const std::vector<float> &values) {
    for (std::size_t i = 0; i < values.size(); ++i) {
      const auto low = config.joint_min_position_deg[start + i];
      const auto high = config.joint_max_position_deg[start + i];
      if (!(std::isfinite(low) && std::isfinite(high) && low <= values[i] && values[i] <= high))
        throw std::runtime_error("Position outside configured range");
    }
  };
  if (layout->joint_count == 21) {
    const std::vector<float> thumb{30, 0, 0, 0, 0}, index{0, 45, 45, 0};
    check(16, thumb);
    check(16, std::vector<float>(5));
    check(12, index);
    check(12, std::vector<float>(4));
    wait_for_motion(hand.motion().move_thumb(thumb, 2s));
    wait_for_motion(hand.motion().move_thumb(std::vector<float>(5), 2s));
    wait_for_motion(hand.motion().move_finger(1, index, 2s));
    wait_for_motion(hand.motion().move_finger(1, std::vector<float>(4), 2s));
  } else {
    const int start = layout->joint_count == 13 ? 6 : 9;
    const auto first = state.motors.positions_deg + start;
    const std::vector<float> initial(first, first + 3);
    check(start, initial);
    auto target = initial;
    for (int i : {1, 2}) {
      if (config.joint_max_position_deg[start + i] - initial[i] >= 2) target[i] += 2;
      else if (initial[i] - config.joint_min_position_deg[start + i] >= 2) target[i] -= 2;
      else continue;
      break;
    }
    if (initial == target) throw std::runtime_error("Insufficient travel");
    auto motion = revo3::MotionOptions::by_duration(2s, 50ms);
    motion.kp.assign(3, 1.f);
    motion.kd.assign(3, 0.1f);
    wait_for_motion(hand.motion().move_finger(1, target, motion));
    wait_for_motion(hand.motion().move_finger(1, initial, motion));
  }
  std::cout << "Finger motion completed\n";
  return 0;
} catch (const std::exception &error) {
  std::cerr << error.what() << '\n';
  return 1;
}
