#include "../common/servo_example.hpp"

using namespace std::chrono_literals;

namespace {
void send_pose(revo3::Hand &hand) {
  const auto positions = servo_example::checked_positions(hand, {});
  auto session = hand.motion().acquire_control("example");
  const auto owner = hand.motion().control_status();
  std::printf("Control source: %s, owner=%llu\n", owner.source.c_str(),
              static_cast<unsigned long long>(owner.owner_id));
  session.send_position(positions);
  std::puts("Position transport complete");
  session.close();
}
}  // namespace

int main(int argc, char **argv) try {
  revo3::DiscoveryOptions options;
  std::optional<revo3::JointField> field;
  bool touch = false, run = false;
  std::vector<std::uint8_t> modules;
  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    if (arg == "--help") {
      std::puts("background_streams [--port PORT] [--protocol auto|modbus|canfd] "
                "[--field positions|velocities|currents] [--touch | --touch-module ID ...] [--run]\n"
                "--field polls a single joint field in place of full state.\n"
                "Read only by default. --run sends the current pose once and can change support.");
      return 0;
    }
    if (arg == "--port" && i + 1 < argc) options.port = argv[++i];
    else if (arg == "--protocol" && i + 1 < argc) {
      const std::string name = argv[++i];
      if (name == "auto") options.protocol = revo3::ProtocolType::Auto;
      else if (name == "modbus") options.protocol = revo3::ProtocolType::Modbus;
      else if (name == "canfd") options.protocol = revo3::ProtocolType::CanFd;
      else throw std::invalid_argument("Expected auto, modbus or canfd");
    }
    else if (arg == "--field" && i + 1 < argc) {
      const std::string name = argv[++i];
      if (name == "positions") field = revo3::JointField::PositionsDeg;
      else if (name == "velocities") field = revo3::JointField::VelocitiesRpm;
      else if (name == "currents") field = revo3::JointField::CurrentsMa;
      else throw std::invalid_argument("Expected positions, velocities or currents");
    }
    else if (arg == "--touch") touch = true;
    else if (arg == "--touch-module" && i + 1 < argc) {
      const std::string value = argv[++i];
      if (value.empty() || value.find_first_not_of("0123456789") != std::string::npos ||
          std::stoul(value) > 255) throw std::invalid_argument("Invalid touch module ID");
      modules.push_back(static_cast<std::uint8_t>(std::stoul(value)));
    }
    else if (arg == "--run") run = true;
    else throw std::invalid_argument("Invalid argument: " + arg);
  }

  if (touch && !modules.empty()) throw std::invalid_argument("Choose all or selected touch modules");
  revo3::Manager manager;
  auto hand = manager.connect_auto(options);
  std::optional<revo3::State::Stream> state;
  std::optional<revo3::State::JointStream> joints;
  if (field) joints.emplace(hand.state().start_joint_stream(*field, 20ms));
  else state.emplace(hand.state().start_stream(20ms));
  const char *unit = field == revo3::JointField::CurrentsMa ? "mA" :
                     field == revo3::JointField::VelocitiesRpm ? "rpm" : "deg";
  auto health = hand.health().start_stream(1s);
  std::optional<revo3::Touch::Stream> tactile;
  if (!modules.empty()) tactile.emplace(hand.touch().start_stream(modules, 50ms));
  else if (touch) tactile.emplace(hand.touch().start_stream(50ms));
  for (int i = 0; i < 3; ++i) {
    float value;
    if (joints) {
      joints->next();
      const auto cached = joints->latest();
      if (!cached) throw std::runtime_error("Empty joint cache");
      value = cached->at(0);
    } else {
      state->next();
      const auto cached = state->latest();
      if (!cached) throw std::runtime_error("Empty state cache");
      value = cached->motors.positions_deg[0];
    }
    const auto stats = joints ? joints->stats() : state->stats();
    std::printf("J0=%.2f %s, samples=%llu, rate=%.2f Hz\n", value, unit,
                static_cast<unsigned long long>(stats.samples), stats.rate_millihz / 1000.0);
  }
  std::printf("System state: %u\n", static_cast<unsigned>(health.next().system_state));
  if (tactile)
    std::printf("Touch sequence: %llu\n", static_cast<unsigned long long>(tactile->next().sequence));
  if (run) send_pose(hand);
  return 0;
} catch (const std::exception &error) {
  std::fprintf(stderr, "%s\n", error.what());
  return 1;
}
