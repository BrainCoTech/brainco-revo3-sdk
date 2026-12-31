#include <revo3/revo3.hpp>

#include "../common/revo3_mit_plan.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <optional>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include <csignal>

namespace {

volatile std::sig_atomic_t g_running = 1;

void signal_handler(int) {
  g_running = 0;
}

constexpr std::array<std::size_t, 6> kTargetJoints = {1, 5, 9, 13, 16, 20};
constexpr int kSegmentDurationMs = 800;
constexpr double kSegmentDurationSeconds = kSegmentDurationMs / 1000.0;
constexpr double kDefaultInitialPositionToleranceDeg = 0.1;
constexpr double kQuinticPeakRateFactor = 1.875;

void print_usage(const char *program) {
  std::printf(
      "Usage: %s [PORT] [--port PORT] [--slave-id ID] "
      "[--joint INDEX] [--range-fraction FRACTION] "
      "[--initial-position-tolerance-deg DEG] [--speed-limit-rpm RPM] --run\n"
      "Supply an application speed limit when device speed limits are unavailable.\n"
      "Initial position tolerance defaults to 0.1 degrees and accepts nonnegative values; "
      "the trajectory uses the nearest configured position limit.\n",
      program);
}

struct ProgramOptions {
  bool run = false;
  bool help = false;
  double initial_position_tolerance_deg = kDefaultInitialPositionToleranceDeg;
  double speed_limit_rpm = 0;
  double range_fraction = 0.5;
  std::optional<std::size_t> joint;
  revo3::DiscoveryOptions discovery;
};

ProgramOptions parse_options(int argc, char **argv) {
  ProgramOptions options;
  for (int index = 1; index < argc; ++index) {
    if (std::strcmp(argv[index], "--run") == 0) {
      options.run = true;
    } else if (std::strcmp(argv[index], "--help") == 0 ||
               std::strcmp(argv[index], "-h") == 0) {
      options.help = true;
    } else if (std::strcmp(argv[index], "--port") == 0 && index + 1 < argc) {
      options.discovery.port = argv[++index];
    } else if (std::strcmp(argv[index], "--joint") == 0 && index + 1 < argc) {
      const std::string text = argv[++index];
      if (text.empty() || !std::all_of(text.begin(), text.end(),
                                       [](unsigned char ch) { return std::isdigit(ch) != 0; })) {
        throw std::invalid_argument("Joint index must be a nonnegative integer");
      }
      std::size_t consumed = 0;
      const auto joint = std::stoul(text, &consumed);
      if (consumed != text.size()) {
        throw std::invalid_argument("Joint index must be a nonnegative integer");
      }
      options.joint = joint;
    } else if (std::strcmp(argv[index], "--range-fraction") == 0 && index + 1 < argc) {
      const std::string text = argv[++index];
      std::size_t consumed = 0;
      const double value = std::stod(text, &consumed);
      if (consumed != text.size() || !(0.05 <= value && value <= 0.95)) {
        throw std::invalid_argument("Range fraction must be between 0.05 and 0.95");
      }
      options.range_fraction = value;
    } else if (std::strcmp(argv[index], "--slave-id") == 0 &&
               index + 1 < argc) {
      const auto value = std::stoul(argv[++index], nullptr, 0);
      if (value > 247) {
        throw std::invalid_argument("slave ID must be in the range 0..247");
      }
      options.discovery.slave_id = static_cast<std::uint8_t>(value);
    } else if (std::strcmp(argv[index], "--initial-position-tolerance-deg") == 0 &&
               index + 1 < argc) {
      const std::string text = argv[++index];
      std::size_t consumed = 0;
      const double value = std::stod(text, &consumed);
      if (consumed != text.size() || !std::isfinite(value) || value < 0.0) {
        throw std::invalid_argument("initial position tolerance must be finite and nonnegative");
      }
      options.initial_position_tolerance_deg = value;
    } else if (std::strcmp(argv[index], "--speed-limit-rpm") == 0 && index + 1 < argc) {
      const std::string text = argv[++index];
      std::size_t consumed = 0;
      const double value = std::stod(text, &consumed);
      if (consumed != text.size() || !(0 < value && value <= 327.67)) {
        throw std::invalid_argument("speed limit must be in (0, 327.67] rpm");
      }
      options.speed_limit_rpm = value;
    } else if (argv[index][0] == '-') {
      throw std::invalid_argument(std::string("unknown or incomplete option: ") +
                                  argv[index]);
    } else if (options.discovery.port.empty()) {
      options.discovery.port = argv[index];
    } else {
      throw std::invalid_argument(std::string("unexpected positional argument: ") +
                                  argv[index]);
    }
  }
  return options;
}

std::size_t run_plan(revo3::Hand &hand, revo3::ServoSession &session,
                     const std::vector<float> &start,
                     const std::vector<float> &target,
                     const std::vector<std::size_t> &joints,
                     std::chrono::milliseconds segment_duration) {
  using clock = std::chrono::steady_clock;
  constexpr auto period = std::chrono::milliseconds(10);
  const double segment_duration_seconds =
      std::chrono::duration<double>(segment_duration).count();
  const revo3::examples::RepeatingMitPlan plan(
      0.0, 1.0, segment_duration_seconds, 1);
  const auto started_at = clock::now();
  auto next_tick = started_at;
  std::size_t cycle = 0;

  while (g_running) {
    const double elapsed =
        std::chrono::duration<double>(clock::now() - started_at).count();
    const auto sample = plan.sample(elapsed);

    auto positions = start;
    std::vector<float> velocities(start.size(), 0.0f);
    std::vector<float> kp(start.size(), 3.0f);
    std::vector<float> kd(start.size(), 0.3f);
    std::vector<float> feedforward_current_ma(start.size(), 0.0f);
    for (const auto joint : joints) {
      const double distance = target[joint] - start[joint];
      positions[joint] =
          static_cast<float>(start[joint] + distance * sample.position);
      velocities[joint] = static_cast<float>(
          distance * sample.velocity_per_second / 6.0);
    }
    session.send_mit(positions, velocities, kp, kd, feedforward_current_ma);
    ++cycle;

    if (cycle % 100 == 0 || sample.finished) {
      const auto state = hand.state().snapshot();
      std::printf("cycle=%zu", cycle);
      for (const auto joint : joints) {
        std::printf(" J%zu=%.2f degree", joint,
                    state.motors.positions_deg[joint]);
      }
      std::printf("\n");
    }
    if (sample.finished) {
      return cycle;
    }
    next_tick += period;
    if (next_tick > clock::now()) {
      std::this_thread::sleep_until(next_tick);
    }
  }
  return cycle;
}

}  // namespace

int main(int argc, char **argv) {
  revo3::init_logging(LOG_LEVEL_INFO, true);
  std::signal(SIGINT, signal_handler);
  try {
    const auto options = parse_options(argc, argv);
    if (options.help) {
      print_usage(argv[0]);
      return 0;
    }
    if (!options.run) {
      std::fprintf(stderr,
                   "Pass --run after checking the work area and independent "
                   "stop path\n");
      return 2;
    }

    std::printf("=== Revo3 C++ Manager MIT Plan Demo ===\n");
    revo3::Manager manager;
    auto hand = manager.connect_auto(options.discovery);
    const auto layout = hand.joint_layout();
    if (!layout) {
      throw std::runtime_error("Joint layout is unavailable");
    }
    const auto count = layout->joint_count;
    auto joints = count == 21
        ? std::vector<std::size_t>(kTargetJoints.begin(), kTargetJoints.end())
        : std::vector<std::size_t>{1};
    if (options.joint) joints = {*options.joint};
    if (std::any_of(joints.begin(), joints.end(), [count](auto joint) { return joint >= count; })) {
      throw std::invalid_argument("Joint index is outside the detected layout");
    }

    const auto state = hand.state().snapshot();
    const auto config = hand.config().snapshot();
    if (!config.speed_limits_available && options.speed_limit_rpm <= 0) {
      throw std::runtime_error("Device speed limits unavailable. Supply an application limit with --speed-limit-rpm.");
    }
    std::vector<float> initial(state.motors.positions_deg,
                               state.motors.positions_deg + count);
    for (std::size_t joint = 0; joint < count; ++joint) {
      const float minimum = config.joint_min_position_deg[joint];
      const float maximum = config.joint_max_position_deg[joint];
      if (!std::isfinite(minimum) || !std::isfinite(maximum) ||
          minimum >= maximum) {
        throw std::runtime_error("Invalid configured position limits for J" +
                                 std::to_string(joint) + ": limits=[" +
                                 std::to_string(minimum) + ", " +
                                 std::to_string(maximum) + "] deg");
      }
      const auto feedback_details =
          "J" + std::to_string(joint) + ": initial=" +
          std::to_string(initial[joint]) + " deg, limits=[" +
          std::to_string(minimum) + ", " + std::to_string(maximum) + "] deg";
      if (!std::isfinite(initial[joint])) {
        throw std::runtime_error("Invalid initial feedback for " + feedback_details);
      }
      if (initial[joint] < minimum || initial[joint] > maximum) {
        const bool below_minimum = initial[joint] < minimum;
        const float excess = below_minimum ? minimum - initial[joint]
                                           : initial[joint] - maximum;
        const auto message =
            "Initial feedback is outside the configured position range for " +
            feedback_details + (below_minimum ? ", below minimum by "
                                             : ", above maximum by ") +
            std::to_string(excess) + " deg";
        if (excess > options.initial_position_tolerance_deg) {
          throw std::runtime_error(message);
        }
        std::fprintf(stderr,
                     "Warning: %s; accepted with initial position tolerance %.4f deg. "
                     "The trajectory uses the nearest configured position limit.\n",
                     message.c_str(), options.initial_position_tolerance_deg);
        initial[joint] = std::clamp(initial[joint], minimum, maximum);
      }
    }
    auto target = initial;
    for (const auto joint : joints) {
      const float minimum = config.joint_min_position_deg[joint];
      const float maximum = config.joint_max_position_deg[joint];
      target[joint] = static_cast<float>(minimum + options.range_fraction * (maximum - minimum));
      const double distance = target[joint] - initial[joint];
      const double minimum_speed = config.speed_limits_available
          ? config.joint_min_speed_rpm[joint] : -options.speed_limit_rpm;
      const double maximum_speed = config.speed_limits_available
          ? config.joint_max_speed_rpm[joint] : options.speed_limit_rpm;
      const double allowed_speed = revo3::examples::round_trip_speed_limit(
          minimum_speed, maximum_speed);
      const double peak_speed = kQuinticPeakRateFactor * std::abs(distance) /
                                kSegmentDurationSeconds / 6.0;
      if (!std::isfinite(allowed_speed) || allowed_speed <= 0.0) {
        throw std::runtime_error("Invalid configured speed limit for J" +
                                 std::to_string(joint));
      }
      if (peak_speed > allowed_speed) {
        const double minimum_duration =
            kQuinticPeakRateFactor * std::abs(distance) / allowed_speed / 6.0;
        throw std::runtime_error(
            "Configured speed limit for J" + std::to_string(joint) +
            " requires duration >= " + std::to_string(minimum_duration) +
            "s");
      }
      std::printf("J%zu: initial=%.2f degree, target=%.2f degree, "
                  "peak_velocity=%.2f/%.2f rpm\n",
                  joint, initial[joint], target[joint], peak_speed,
                  allowed_speed);
    }

    std::printf("Executing MIT trajectory for %zu selected joints (800ms outbound + 800ms return)\n",
                joints.size());
    const auto command_timeout = std::chrono::milliseconds(count == 21 ? 100 : 1000);
    auto session = hand.motion().open_servo(command_timeout);
    const std::vector<float> zeros(count, 0.0f);
    const auto clear_gains = [&]() {
      session.send_mit(initial, zeros, zeros, zeros, zeros);
    };
    const auto started_at = std::chrono::steady_clock::now();
    std::size_t command_count = 0;
    double motion_elapsed = 0.0;
    try {
      command_count =
          run_plan(hand, session, initial, target, joints,
                   std::chrono::milliseconds(kSegmentDurationMs));
      motion_elapsed = std::chrono::duration<double>(
                           std::chrono::steady_clock::now() - started_at)
                           .count();
      clear_gains();
    } catch (...) {
      try {
        clear_gains();
      } catch (const std::exception &cleanup_error) {
        std::fprintf(stderr, "Failed to clear MIT gains: %s\n",
                     cleanup_error.what());
      }
      session.close();
      throw;
    }
    session.close();
    hand.close();
    manager.close();
    std::printf("MIT rate: %.1f Hz actual, 100 Hz requested\n",
                command_count / motion_elapsed);
    if (!g_running) {
      std::fprintf(stderr, "MIT plan interrupted after clearing gains.\n");
      return 130;
    }
    std::printf("MIT plan executed successfully.\n");
    return 0;
  } catch (const std::invalid_argument &error) {
    std::fprintf(stderr, "Invalid argument: %s\n", error.what());
    print_usage(argv[0]);
    return 2;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Error: %s\n", error.what());
    return 1;
  }
}
