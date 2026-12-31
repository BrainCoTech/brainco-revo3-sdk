#include <revo3/revo3.hpp>
#include <iostream>
#include <thread>
#include <chrono>
#include <stdexcept>
#include <string>

int main(int argc, char **argv) try {
  revo3::DiscoveryOptions options;
  std::string action = "inspect";
  bool run = false;
  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    if (arg == "--help" || arg == "-h") {
      std::cout << "recovery [--port PORT] [--slave-id ID] "
                   "[--action inspect|stop|clear|conflict|reconnect] [--run]\n";
      return 0;
    }
    if (arg == "--run") { run = true; continue; }
    if (++i >= argc) throw std::invalid_argument("Missing value for " + arg);
    const std::string value = argv[i];
    if (arg == "--port") options.port = value;
    else if (arg == "--action") action = value;
    else if (arg == "--slave-id") {
      std::size_t end;
      const int id = std::stoi(value, &end, 0);
      if (id < 1 || id > 255 || end != value.size()) throw std::invalid_argument("Invalid slave ID");
      options.slave_id = static_cast<std::uint8_t>(id);
    } else throw std::invalid_argument("Unknown argument " + arg);
  }
  if (action != "inspect" && action != "reconnect") {
    if (action != "stop" && action != "clear" && action != "conflict")
      throw std::invalid_argument("Unknown action");
    if (!run) throw std::invalid_argument("Check the target and workspace before passing --run");
  }
  std::string serial;
  if (action == "reconnect") {
    {
      revo3::Manager first;
      auto initial = first.connect_auto(options);
      serial = initial.device_info().serial_number;
      if (serial.empty()) throw std::runtime_error("Cannot verify identity without SN");
      initial.close();
      first.close();
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(300));
  }
  revo3::Manager manager;
  auto hand = manager.connect_auto(options);
  if (action == "stop") hand.motion().software_stop();
  else if (action == "clear") hand.motion().clear_software_stop();
  else if (action == "reconnect") {
    if (hand.device_info().serial_number != serial)
      throw std::runtime_error("Unexpected hand after reconnection");
  } else if (action == "conflict") {
    auto owner = hand.motion().open_servo();
    try {
      auto second = hand.motion().open_servo();
      second.close();
      throw std::runtime_error("Expected a control conflict");
    } catch (const revo3::SdkError &error) {
      if (error.code() != revo3::SdkErrorCode::ControlConflict) throw;
      std::cout << "ControlConflict: release the existing owner before opening another session\n";
    }
    owner.close();
  }
  const auto stopped = hand.config().snapshot().software_stop_enabled;
  const auto health = hand.health().snapshot();
  const auto state = hand.state().snapshot();
  const auto layout = hand.joint_layout();
  if (!layout || layout->joint_count > REVO3_DEVICE_CONFIG_JOINT_COUNT)
    throw std::runtime_error("Invalid joint layout");
  std::cout << "SN=" << hand.device_info().serial_number << " stopped=" << stopped
            << " safety=" << +health.safety_state << " error=" << +health.system_error_code
            << " faults=" << health.faulted_motor_count << " positions_deg=";
  for (int i = 0; i < layout->joint_count; ++i) std::cout << ' ' << state.motors.positions_deg[i];
  std::cout << '\n';
  if ((action == "stop" || action == "clear") && stopped != (action == "stop"))
    throw std::runtime_error("Stop readback mismatch");
  return 0;
} catch (const revo3::SdkError &e) {
  std::cerr << e.what() << " effect=" << static_cast<int>(e.operation_effect())
            << " recovery=" << static_cast<int>(e.recovery_requirement())
            << ". Check connection and state before retrying. No automatic write retry.\n";
  return 1;
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}
