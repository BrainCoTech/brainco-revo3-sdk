#include <revo3/revo3.hpp>

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <string>

int main(int argc, char **argv) {
  revo3::init_logging(LOG_LEVEL_INFO, true);
  using namespace std::chrono_literals;

  revo3::DiscoveryOptions discovery;
  bool calibrate = false;
  bool reboot = false;
  bool run = false;
  int new_slave_id = 0;
  std::string action;
  double timeout = 30;
  try {
    for (int i = 1; i < argc; ++i) {
      const std::string key = argv[i];
      auto next = [&]() -> std::string {
        if (++i >= argc) throw std::invalid_argument("Missing value for " + key);
        return argv[i];
      };
      if (key == "--help" || key == "-h") {
        std::puts("device_operations [--port PORT] [--slave-id ID] [--timeout SEC] "
                  "[inspect|set-id --new-slave-id ID|calibrate|reboot] [--run]\n"
                  "Isolate the target hand before changing ID. Writes require --run.");
        return 0;
      } else if (key == "--run") run = true;
      else if (key == "--port") discovery.port = next();
      else if (key == "--new-slave-id" || key == "--slave-id" || key == "--timeout") {
        const auto value = next();
        std::size_t end = 0;
        if (key == "--timeout") {
          timeout = std::stod(value, &end);
          if (!std::isfinite(timeout) || timeout <= 0 || timeout > 2147483)
            throw std::invalid_argument("Invalid operation timeout");
        } else {
          int id = std::stoi(value, &end, 0);
          if (id < 1 || id > (key == "--slave-id" ? 255 : 247))
            throw std::invalid_argument("Invalid slave ID");
          if (key == "--slave-id") discovery.slave_id = id;
          else new_slave_id = id;
        }
        if (end != value.size()) throw std::invalid_argument("Invalid " + key);
      } else if (key == "inspect" || key == "set-id" || key == "calibrate" || key == "reboot" ||
                 key == "--calibrate" || key == "--reboot") {
        if (!action.empty()) throw std::invalid_argument("Choose one action");
        action = key[0] == '-' ? key.substr(2) : key;
      } else if (key.size() && key[0] != '-' && discovery.port.empty() && action.empty())
        discovery.port = key;
      else throw std::invalid_argument("Unexpected argument: " + key);
    }
    if (action == "set-id" && !new_slave_id) throw std::invalid_argument("set-id requires --new-slave-id ID");
    if (!action.empty() && action != "set-id" && new_slave_id)
      throw std::invalid_argument("Only set-id accepts --new-slave-id");
    calibrate = action == "calibrate";
    reboot = action == "reboot";
    if ((calibrate || reboot) && !run) throw std::invalid_argument("Calibration and reboot require --run");
    revo3::Manager manager;
    auto hand = manager.connect_auto(discovery);
    // A later touch read failure does not discard successful motor reads.
    try {
      hand.refresh_device_info();
    } catch (const revo3::SdkError &error) {
      std::fprintf(stderr, "Device metadata refresh incomplete: %s\n", error.what());
    }
    try {
      hand.refresh_firmware_info();
    } catch (const revo3::SdkError &error) {
      std::fprintf(stderr, "Firmware metadata refresh incomplete: %s\n", error.what());
    }
    for (const auto &sn : hand.device_info().motor_serial_numbers) {
      std::printf("Motor SN: %s\n", sn.c_str());
    }
    for (const auto &version : hand.firmware_info().motor_firmware_versions) {
      std::printf("Motor firmware: %s\n", version.c_str());
    }
    const auto config = hand.config().snapshot();
    if (const auto layout = hand.joint_layout()) {
      for (std::size_t j = 0; j < layout->joint_count; ++j)
        std::printf("J%zu protection current: %.0f mA\n", j, config.joint_protect_current_ma.at(j));
    }

    const auto runtime = hand.config().runtime_options();
    std::printf("DeviceConfig: slave=%u RS485=%u CANFD=%u buzzer=%s vibration=%s "
                "power_on_auto_calibration=%s auto_clear_motor_faults=%s\n",
                config.slave_id, config.rs485_baudrate, config.canfd_baudrate,
                config.buzzer_enabled ? "on" : "off",
                config.vibration_enabled ? "on" : "off",
                config.power_on_auto_calibration_enabled ? "on" : "off",
                config.auto_clear_motor_faults_enabled ? "on" : "off");
    std::printf("RuntimeOptions: state=%lldms touch=%lldms health=%lldms servo_command_timeout=%lldms\n",
                static_cast<long long>(runtime.state_subscription_period.count()),
                static_cast<long long>(runtime.touch_subscription_period.count()),
                static_cast<long long>(runtime.health_subscription_period.count()),
                static_cast<long long>(runtime.servo_command_timeout.count()));

    if (new_slave_id) {
      if (!run) {
        std::printf("Read-only: would set slave ID to %d; add --run to write\n", new_slave_id);
        return 0;
      }
      const auto serial_number = hand.device_info().serial_number;
      try {
        hand.config().set_slave_id(static_cast<std::uint8_t>(new_slave_id));
      } catch (...) {
        manager.close();
        throw;
      }
      manager.close();
      revo3::Manager new_manager;
      discovery.slave_id = static_cast<std::uint8_t>(new_slave_id);
      discovery.broadcast = false;
      auto new_hand = new_manager.connect_auto(discovery);
      const auto actual_config = new_hand.config().snapshot();
      if (actual_config.slave_id != new_slave_id ||
          (!serial_number.empty() && new_hand.device_info().serial_number != serial_number)) {
        throw std::runtime_error("Rediscovered device has an unexpected identity");
      }
      std::printf("New Manager connected; verified slave ID: %u\n", actual_config.slave_id);
      new_hand.close();
      new_manager.close();
      return 0;
    }

    if (calibrate) {
      hand.calibration().calibrate_joints();
      std::printf("Calibration command sent\n");
    }
    if (reboot) {
      auto operation = hand.maintenance().reboot();
      std::printf("Reboot state=%d\n",
                  static_cast<int>(operation.wait(std::chrono::milliseconds(std::llround(timeout * 1000)))));
    }
    return 0;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Error: %s\n", error.what());
    return 1;
  }
}
