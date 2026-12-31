#include <revo3/revo3.hpp>
#include "../common/teaching_mode_check.hpp"

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string>

int main(int argc, char **argv) {
  revo3::init_logging(LOG_LEVEL_INFO, true);
  using namespace std::chrono_literals;

  bool run = false;
  revo3::DiscoveryOptions discovery;
  auto duration = 5000ms;
  auto period = 10ms;

  try {
    for (int index = 1; index < argc; ++index) {
      const std::string argument = argv[index];
      if (argument == "--help" || argument == "-h") {
        std::printf("Usage: %s [PORT] [--duration-ms MS] [--period-ms MS] --move\n",
                    argv[0]);
        return 0;
      }
      if (argument == "--move" || argument == "--run") {
        run = true;
      } else if ((argument == "--duration-ms" || argument == "--period-ms") &&
                 index + 1 < argc) {
        const std::string value = argv[++index];
        std::size_t consumed = 0;
        const auto milliseconds = std::stoi(value, &consumed);
        if (consumed != value.size() || milliseconds <= 0) {
          throw std::invalid_argument(argument + " requires positive milliseconds");
        }
        (argument == "--duration-ms" ? duration : period) =
            std::chrono::milliseconds(milliseconds);
      } else if (!argument.empty() && argument.front() != '-' && discovery.port.empty()) {
        discovery.port = argument;
      } else {
        throw std::invalid_argument("Unknown or incomplete option: " + argument);
      }
    }
    if (!run) {
      std::fprintf(stderr, "Teaching changes motor control; pass --move to continue.\n");
      return 2;
    }

    if (period > duration) throw std::invalid_argument("Period exceeds duration");
    revo3::Manager manager;
    auto hand = manager.connect_auto(discovery);
    const auto layout = hand.joint_layout();
    const auto identity = hand.device_info();
    if (!layout || layout->layout_id.empty() || identity.product_code.empty() ||
        identity.hand_side == revo3::HandSide::Unknown ||
        (layout->joint_count != 13 && layout->joint_count != 16 && layout->joint_count != 21)) {
      throw std::runtime_error("Cannot verify device identity or joint layout");
    }
    using Clock = std::chrono::steady_clock;
    std::printf("Recording with %.3f s requested duration and %.3f s period.\n",
                std::chrono::duration<double>(duration).count(),
                std::chrono::duration<double>(period).count());
    std::fflush(stdout);
    auto started = Clock::now();
    const auto trajectory = hand.motion().teach_hand(duration, period);
    // The legacy command records and replays on one connection without an external file.
    const auto current = hand.device_info();
    const auto active = hand.joint_layout();
    if (trajectory.empty() || !active || layout->layout_id != active->layout_id ||
        layout->joint_count != active->joint_count || current.hand_side != identity.hand_side ||
        current.product_code != identity.product_code || current.serial_number != identity.serial_number) {
      throw std::runtime_error("Empty recording or device mismatch");
    }
    const auto config = hand.config().snapshot();
    const auto health = hand.health().snapshot();
    if (config.software_stop_enabled || revo3_example::teaching_mode_blocks_motion(config) || health.system_error_code ||
        health.system_state || health.faulted_motor_count || health.safety_state >= 2) {
      throw std::runtime_error("Check health, teaching mode and software stop before replay");
    }
    for (const auto &frame : trajectory) {
      if (frame.size() != active->joint_count) throw std::runtime_error("Unexpected frame width");
      for (size_t j = 0; j < frame.size(); ++j) {
        const auto low = config.joint_min_position_deg[j], high = config.joint_max_position_deg[j];
        if (!std::isfinite(low) || !std::isfinite(high) || !(low <= frame[j] && frame[j] <= high))
          throw std::runtime_error("Trajectory exceeds limits at J" + std::to_string(j));
      }
    }
    const auto state = hand.state().snapshot();
    for (size_t j = 0; j < active->joint_count; ++j) {
      if (!(std::abs(state.motors.positions_deg[j] - trajectory.front()[j]) <= 2.0f))
        throw std::runtime_error("Start posture mismatch at J" + std::to_string(j) +
                                 ". Use teach_replay to record and replay separately.");
    }
    std::printf("Recorded %zu frames in %.2f s. Replaying now.\n", trajectory.size(),
                std::chrono::duration<double>(Clock::now() - started).count());
    std::fflush(stdout);
    started = Clock::now();
    hand.motion().replay_hand(trajectory, period, 1.0F, 0.1F);
    std::printf("Replay completed in %.2f s.\n",
                std::chrono::duration<double>(Clock::now() - started).count());
    return 0;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Error: %s\n", error.what());
    return 1;
  }
}
