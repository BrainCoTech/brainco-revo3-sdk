#include <revo3/revo3.hpp>

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace {

enum class MoveScope { None, Hand, Joint, Finger, Thumb };
constexpr std::uint8_t kSafetyRecoveryRequired = 2;
constexpr std::uint8_t kSafetyFaulted = 3;

bool health_has_fault(const revo3::HealthSnapshot &health) {
  return health.safety_state == kSafetyRecoveryRequired ||
         health.safety_state == kSafetyFaulted || health.system_state != 0 ||
         health.system_error_code != 0 || health.faulted_motor_count != 0;
}

const char *operation_state_name(revo3::OperationState state) {
  switch (state) {
  case revo3::OperationState::Pending:
    return "Pending";
  case revo3::OperationState::Running:
    return "Running";
  case revo3::OperationState::Succeeded:
    return "Succeeded";
  case revo3::OperationState::Cancelled:
    return "Cancelled";
  case revo3::OperationState::Preempted:
    return "Preempted";
  case revo3::OperationState::Failed:
    return "Failed";
  case revo3::OperationState::Indeterminate:
    return "Indeterminate";
  }
  return "Unknown";
}

}  // namespace

int main(int argc, char **argv) {
  using namespace std::chrono_literals;
  revo3::init_logging(LOG_LEVEL_INFO, true);

  try {
    revo3::DiscoveryOptions discovery;
    MoveScope move_scope = MoveScope::None;
    bool allow_unhealthy = false;
    unsigned long joint_index = 1;
    float joint_angle = 30.0F;
    bool explicit_angle = false;
    bool explicit_joint = false;
    for (int index = 1; index < argc; ++index) {
      if (std::strcmp(argv[index], "--help") == 0 || std::strcmp(argv[index], "-h") == 0) {
        std::printf(
            "Usage: %s [--port <name>] [--move | --move-joint | --move-finger | --move-thumb] "
            "[--joint-index INDEX] [--angle DEG] [--strict-health | --allow-unhealthy]\n\n"
            "Options:\n"
            "  --port <name>      Optional serial or CAN port (e.g. /dev/ttyUSB0)\n"
            "  --move             Move the whole hand (4-finger flex & return)\n"
            "  --move-joint       Move a single joint (J1 by default)\n"
            "  --joint-index      Select the logical joint for --move-joint\n"
            "  --angle            Target in degrees (default 45 for --move, 30 for other scopes)\n"
            "  --move-finger      Move a single finger (index finger)\n"
            "  --move-thumb       Move the thumb\n"
            "  --strict-health    Refuse motion when Health/State reports fault (default)\n"
            "  --allow-unhealthy  Allow motion despite Health/State warnings\n",
            argv[0]);
        return 0;
      } else if (std::strcmp(argv[index], "--port") == 0 && index + 1 < argc) {
        discovery.port = argv[++index];
      } else if (std::strcmp(argv[index], "--move") == 0) {
        if (move_scope != MoveScope::None) throw std::invalid_argument("Choose one motion scope");
        move_scope = MoveScope::Hand;
      } else if (std::strcmp(argv[index], "--move-joint") == 0) {
        if (move_scope != MoveScope::None) throw std::invalid_argument("Choose one motion scope");
        move_scope = MoveScope::Joint;
      } else if (std::strcmp(argv[index], "--joint-index") == 0 && index + 1 < argc) {
        const std::string value = argv[++index];
        if (value.empty() || !std::all_of(value.begin(), value.end(),
                                          [](unsigned char ch) { return std::isdigit(ch) != 0; })) {
          throw std::invalid_argument("--joint-index requires a nonnegative integer");
        }
        std::size_t consumed = 0;
        joint_index = std::stoul(value, &consumed);
        explicit_joint = true;
        if (consumed != value.size()) {
          throw std::invalid_argument("--joint-index requires a nonnegative integer");
        }
      } else if (std::strcmp(argv[index], "--angle") == 0 && index + 1 < argc) {
        const std::string value = argv[++index];
        std::size_t consumed = 0;
        joint_angle = std::stof(value, &consumed);
        if (consumed != value.size() || !std::isfinite(joint_angle)) {
          throw std::invalid_argument("--angle requires a finite angle");
        }
        explicit_angle = true;
      } else if (std::strcmp(argv[index], "--move-finger") == 0) {
        if (move_scope != MoveScope::None) throw std::invalid_argument("Choose one motion scope");
        move_scope = MoveScope::Finger;
      } else if (std::strcmp(argv[index], "--move-thumb") == 0) {
        if (move_scope != MoveScope::None) throw std::invalid_argument("Choose one motion scope");
        move_scope = MoveScope::Thumb;
      } else if (std::strcmp(argv[index], "--strict-health") == 0) {
        allow_unhealthy = false;
      } else if (std::strcmp(argv[index], "--allow-unhealthy") == 0) {
        allow_unhealthy = true;
      } else if (argv[index][0] != '-' && discovery.port.empty()) {
        discovery.port = argv[index];
      } else {
        throw std::invalid_argument(std::string("Unknown or incomplete option: ") + argv[index]);
      }
    }

    if (explicit_joint && move_scope != MoveScope::Joint)
      throw std::invalid_argument("--joint-index requires --move-joint");
    if (explicit_angle && move_scope == MoveScope::None)
      throw std::invalid_argument("--angle requires a motion scope");
    if (!explicit_angle && move_scope == MoveScope::Hand) joint_angle = 45.0F;

    revo3::Manager manager;
    auto hand = manager.connect_auto(discovery);

    const auto device_info = hand.device_info();
    const auto firmware_info = hand.firmware_info();
    const auto layout = hand.joint_layout();
    if (!layout) {
      throw std::runtime_error("Joint layout is unavailable");
    }

    std::printf("Device:   %s (%s)\n",
                device_info.serial_number.empty() ? "unknown" : device_info.serial_number.c_str(),
                device_info.hand_side == revo3::HandSide::Right ? "Right" : "Left");
    std::printf("Slave ID: %u\n", hand.slave_id());
    std::printf("Product code: %s | Hardware revision: %s | Firmware: %s\n",
                device_info.product_code.empty()
                    ? "unknown"
                    : device_info.product_code.c_str(),
                device_info.hardware_revision.empty()
                    ? "unknown"
                    : device_info.hardware_revision.c_str(),
                firmware_info.controller_firmware_version.empty()
                    ? "unknown"
                    : firmware_info.controller_firmware_version.c_str());
    std::printf("Layout:   %s (%u DOF)\n\n", layout->layout_id.c_str(),
                layout->joint_count);

    const auto state = hand.state().snapshot();
    const std::size_t count = layout->joint_count;
    std::printf("Positions (%zu): [", count);
    for (std::size_t i = 0; i < count; ++i) {
      std::printf("%s%.2f", i == 0 ? "" : ", ", state.motors.positions_deg[i]);
    }
    std::printf("]\nVelocities (%zu): [", count);
    for (std::size_t i = 0; i < count; ++i) {
      std::printf("%s%.2f", i == 0 ? "" : ", ", state.motors.velocities_rpm[i]);
    }
    std::printf("]\nCurrents (%zu): [", count);
    for (std::size_t i = 0; i < count; ++i) {
      std::printf("%s%.2f", i == 0 ? "" : ", ", state.motors.currents_ma[i]);
    }
    std::printf("]\nOperating states (%zu): [", count);
    for (std::size_t i = 0; i < count; ++i) {
      std::printf("%s0x%04X", i == 0 ? "" : ", ", state.motors.operating_states[i]);
    }
    std::printf("]\n");
    const auto health = hand.health().snapshot();
    std::printf("Health: system_state=%u system_error=%u faulted_motor_count=%u\n",
                health.system_state, health.system_error_code,
                health.faulted_motor_count);

    if (move_scope != MoveScope::None) {
      const bool health_fault = health_has_fault(health);
      if (!allow_unhealthy && health_fault) {
        throw std::runtime_error(
            "Refusing to move because strict Health preflight found a fault");
      }
      if (health_fault) {
        std::printf("Warning: Health preflight found safety=%u "
                    "system_state=%u system_error=%u faulted_motor_count=%u; "
                    "continuing because --allow-unhealthy is set.\n",
                    health.safety_state, health.system_state,
                    health.system_error_code, health.faulted_motor_count);
      }
      if (move_scope == MoveScope::Hand) {
        std::printf("Phase 1: Flexing fingers to %.1f deg...\n", joint_angle);
        std::vector<float> flex_targets(
            state.motors.positions_deg,
            state.motors.positions_deg + layout->joint_count);
        const std::vector<int> flex_joints = layout->joint_count == 13
            ? std::vector<int>{0, 1, 2, 3, 4, 5, 7, 8}
            : layout->joint_count == 16 ? std::vector<int>{1, 2, 4, 5, 7, 8, 10, 11}
                                        : std::vector<int>{1, 2, 5, 6, 9, 10, 13, 14};
        const auto config = hand.config().snapshot();
        for (int joint : flex_joints) {
          if (!(config.joint_min_position_deg[joint] <= joint_angle &&
                joint_angle <= config.joint_max_position_deg[joint])) {
            throw std::invalid_argument("Flexion target is outside the configured joint limits");
          }
          flex_targets[static_cast<std::size_t>(joint)] = joint_angle;
        }
        auto motion1 = hand.motion().move_to(flex_targets, 1500ms);
        const auto res1 = motion1.wait(5s);
        std::printf("Motion 1 (Flex): %s (%d)\n", operation_state_name(res1),
                    static_cast<int>(res1));
        if (res1 != revo3::OperationState::Succeeded) {
          return 1;
        }

        std::this_thread::sleep_for(500ms);

        std::printf("Phase 2: Returning fingers to their initial positions...\n");
        std::vector<float> extend_targets(
            state.motors.positions_deg,
            state.motors.positions_deg + layout->joint_count);
        auto motion2 = hand.motion().move_to(extend_targets, 1500ms);
        const auto res2 = motion2.wait(5s);
        std::printf("Motion 2 (Return): %s (%d)\n",
                    operation_state_name(res2), static_cast<int>(res2));
        if (res2 != revo3::OperationState::Succeeded) {
          return 1;
        }
      } else {
        revo3::OperationHandle motion;
        if (move_scope == MoveScope::Joint) {
          if (joint_index >= layout->joint_count) {
            throw std::invalid_argument("Joint index is outside the detected layout");
          }
          const auto config = hand.config().snapshot();
          if (!(config.joint_min_position_deg[joint_index] <= joint_angle &&
                joint_angle <= config.joint_max_position_deg[joint_index])) {
            throw std::invalid_argument("Target is outside the configured joint limits");
          }
          motion = hand.motion().move_joint(static_cast<std::uint16_t>(joint_index),
                                            joint_angle, 1500ms);
        } else if (move_scope == MoveScope::Finger) {
          motion = hand.motion().flex_finger(1, joint_angle, 1500ms);
        } else if (move_scope == MoveScope::Thumb) {
          const auto thumb_start = layout->joint_count == 13 ? 9 : layout->joint_count == 16 ? 12 : 16;
          std::vector<float> targets(state.motors.positions_deg + thumb_start,
                                     state.motors.positions_deg + layout->joint_count);
          targets.back() = joint_angle;
          if (layout->joint_count == 21) {
            targets[1] = joint_angle;
            targets[2] = joint_angle;
          }
          motion = hand.motion().move_thumb(targets, 1500ms);
        }
        const auto result = motion.wait(5s);
        std::printf("Motion state: %s (%d)\n", operation_state_name(result),
                    static_cast<int>(result));
        if (result != revo3::OperationState::Succeeded) {
          return 1;
        }
      }
    }

    // Explicit close is optional. RAII closes Hand and Manager on scope exit.
    hand.close();
    return 0;
  } catch (const revo3::SdkError &error) {
    std::fprintf(stderr, "Revo3 error: %s (effect=%u, recovery=%u)\n",
                 error.what(), static_cast<unsigned>(error.operation_effect()),
                 static_cast<unsigned>(error.recovery_requirement()));
    return 1;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Error: %s\n", error.what());
    return 1;
  }
}
