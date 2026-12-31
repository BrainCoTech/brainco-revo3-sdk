#include <revo3/revo3.hpp>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <vector>

using namespace std::chrono_literals;

namespace {
void wait_for_motion(revo3::OperationHandle motion, std::chrono::seconds timeout) {
  const auto state = motion.wait(timeout);
  if (state != revo3::OperationState::Succeeded) {
    throw std::runtime_error("Motion ended in state " + std::to_string(static_cast<int>(state)));
  }
}

void run_trajectory(revo3::Hand &hand) {
  const auto layout = hand.joint_layout();
  if (!layout || (layout->joint_count != 13 && layout->joint_count != 16 &&
                  layout->joint_count != 21)) {
    throw std::runtime_error("Unsupported joint layout");
  }
  const auto config = hand.config().snapshot();
  const auto check_target = [&](std::size_t joint, float target) {
    if (!(config.joint_min_position_deg[joint] <= target &&
          target <= config.joint_max_position_deg[joint])) {
      throw std::runtime_error("Target outside configured limits for J" + std::to_string(joint));
    }
  };
  const auto count = layout->joint_count;
  const auto timed = revo3::MotionOptions::by_duration(1500ms, 10ms);
  if (count != 21) {
    const auto state = hand.state().snapshot();
    const auto *positions = state.motors.positions_deg;
    const std::vector<float> initial(positions, positions + count);
    for (std::size_t i = 0; i < initial.size(); ++i) {
      check_target(i, initial[i]);
    }
    float target = std::min(initial[1] + 5.0F, config.joint_max_position_deg[1]);
    if (target == initial[1]) {
      target = std::max(initial[1] - 5.0F, config.joint_min_position_deg[1]);
    }
    if (target == initial[1]) {
      throw std::runtime_error("J1 has no available travel");
    }
    std::printf("J1: %.2f -> %.2f deg, then restore the starting posture\n", initial[1], target);
    wait_for_motion(hand.motion().move_joint(1, target, timed), 3s);
    wait_for_motion(hand.motion().move_to(initial, timed), 3s);
    return;
  }

  const auto speed = revo3::MotionOptions::by_speed(25.0F, 10ms);
  const std::vector<float> zero(count, 0.0F);
  auto targets = zero;
  for (const auto joint : {2, 6, 10, 14, 18}) {
    targets[joint] = 45.0F;
  }
  check_target(3, 30.0F);
  for (std::size_t i = 0; i < targets.size(); ++i) {
    check_target(i, targets[i]);
    check_target(i, zero[i]);
  }
  std::puts("J3: 30 deg over 1.5 s, then 0 deg at 25 rpm");
  wait_for_motion(hand.motion().move_joint(3, 30.0F, timed), 3s);
  wait_for_motion(hand.motion().move_joint(3, 0.0F, speed), 5s);
  std::puts("Full hand: custom gains, then return to zero at 25 rpm");
  auto options = revo3::MotionOptions::by_duration(2s, 10ms);
  options.with_gains(5.0F, 0.5F);
  wait_for_motion(hand.motion().move_to(targets, options), 4s);
  wait_for_motion(hand.motion().move_to(zero, speed), 8s);
}
}  // namespace

int main(int argc, char **argv) {
  try {
    revo3::DiscoveryOptions discovery;
    bool move = false;
    for (int i = 1; i < argc; ++i) {
      const std::string arg = argv[i];
      if (arg == "--move" || arg == "--run") {
        move = true;
      } else if (arg == "--port" && i + 1 < argc) {
        discovery.port = argv[++i];
      } else if (arg == "--help" || arg == "-h") {
        std::printf("Usage: %s [--port PORT] --move\n", argv[0]);
        return 0;
      } else {
        throw std::invalid_argument("Unknown or incomplete option: " + arg);
      }
    }
    if (!move) {
      std::puts("No connection opened and no motion command sent. Pass --move to run.");
      return 0;
    }
    revo3::Manager manager;
    auto hand = manager.connect_auto(discovery);
    run_trajectory(hand);
    hand.close();
    return 0;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Trajectory failed: %s\n", error.what());
    return 1;
  }
}
