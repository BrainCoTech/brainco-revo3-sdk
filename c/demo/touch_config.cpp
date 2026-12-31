#include <revo3/revo3.hpp>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

template <typename Touch>
static void check_config(Touch &touch, int count, double interval, bool test_tare, bool test_modes) {
  using namespace std::chrono_literals;
  using Mode = revo3::TouchReadMode;
  const auto layout = touch.layout();
  if (layout.modules.empty()) throw std::runtime_error("No tactile modules detected");
  std::printf("Touch modules: %zu\n", layout.modules.size());
  // Check mode support before any write, including a combined tare request.
  Mode original = Mode::PointArray;
  std::printf("Enabled mask: 0x%04x\n", static_cast<unsigned>(touch.enabled_mask()));
  bool has_read_mode = false;
  for (const auto &module : layout.modules) {
    const bool pressure = module.read_mode_available;
    has_read_mode |= pressure;
    if (module.value_mode_available) {
      const auto mode = touch.value_mode(module.module_id);
      std::printf("Module %u value mode: %s\n", module.module_id,
                  mode == revo3::TouchValueMode::Force ? "Force" : "ADC");
    }
  }
  if (test_modes || has_read_mode) {
    original = touch.read_mode();
    std::printf("Read mode: %s\n", original == Mode::PointArray ? "PointArray" : "LegacyForceSummary");
  }
  auto report_frame = [&](const std::string &label) {
    const auto frame = touch.snapshot();
    std::size_t valid = 0;
    for (const auto &m : frame.modules)
      if (m.sample_state == revo3::TouchSampleState::Valid) ++valid;
    std::printf("%s: %zu/%zu valid modules\n", label.c_str(), valid, frame.modules.size());
  };
  for (int i = 0; i < count; ++i) {
    report_frame("Frame " + std::to_string(i + 1));
    if (i + 1 < count) std::this_thread::sleep_for(std::chrono::duration<double>(interval));
  }
  if (test_tare) {
    touch.tare();
    std::this_thread::sleep_for(100ms);
    report_frame("Post-tare");
  }
  if (!test_modes) return;
  const auto alternate = original == Mode::PointArray ? Mode::LegacyForceSummary : Mode::PointArray;
  auto restore = [&] {
    touch.set_read_mode(original);
    std::this_thread::sleep_for(50ms);
    if (touch.read_mode() != original) throw std::runtime_error("Mode restore readback mismatch");
    std::printf("Restored %s\n", original == Mode::PointArray ? "PointArray" : "LegacyForceSummary");
  };
  try {
    touch.set_read_mode(alternate);
    std::this_thread::sleep_for(50ms);
    if (touch.read_mode() != alternate) throw std::runtime_error("Mode readback mismatch");
    report_frame(alternate == Mode::PointArray ? "PointArray" : "LegacyForceSummary");
  } catch (...) {
    try {
      restore();
    } catch (const std::exception &error) {
      std::fprintf(stderr, "Warning: could not restore read mode: %s\n", error.what());
    } catch (...) {
      std::fprintf(stderr, "Warning: could not restore read mode\n");
    }
    throw;
  }
  restore();
}

int main(int argc, char **argv) {
  revo3::init_logging(LOG_LEVEL_INFO, true);

  try {
    revo3::DiscoveryOptions discovery;
    bool test_tare = false, test_modes = false;
    int count = 5;
    double interval = 0.1;
    for (int i = 1; i < argc; ++i) {
      const std::string arg = argv[i];
      auto next = [&]() -> std::string {
        if (++i >= argc) throw std::invalid_argument("Missing value after " + arg);
        return argv[i];
      };
      if (arg == "--help" || arg == "-h") {
        std::puts("touch_config [--port PORT] [--protocol auto|rs485|canfd] [--slave-id ID] "
                  "[--count N] [--interval SEC] [--test-tare] [--test-modes]\n"
                  "Read-only by default. Unload all sensors before --test-tare.");
        return 0;
      }
      if (arg == "--test-tare") test_tare = true;
      else if (arg == "--test-modes") test_modes = true;
      else if (arg == "--port") discovery.port = next();
      else if (arg == "--protocol") {
        const auto value = next();
        if (value == "rs485" || value == "modbus") discovery.protocol = revo3::ProtocolType::Modbus;
        else if (value == "canfd") discovery.protocol = revo3::ProtocolType::CanFd;
        else if (value != "auto") throw std::invalid_argument("Unknown protocol");
      } else if (arg == "--count" || arg == "--interval" || arg == "--slave-id") {
        const auto value = next();
        std::size_t end;
        if (arg == "--interval") interval = std::stod(value, &end);
        else if (arg == "--count") count = std::stoi(value, &end);
        else {
          int id = std::stoi(value, &end, 0);
          if (id < 1 || id > 255) throw std::invalid_argument("Invalid slave ID");
          discovery.slave_id = id;
        }
        if (end != value.size() || !std::isfinite(interval) || interval < 0 || count < 1)
          throw std::invalid_argument("Invalid " + arg);
      } else if (!arg.empty() && arg.front() != '-' && discovery.port.empty()) discovery.port = arg;
      else throw std::invalid_argument("Invalid argument " + arg);
    }

    revo3::Manager manager;
    auto hand = manager.connect_auto(discovery);
    auto touch = hand.touch();
    check_config(touch, count, interval, test_tare, test_modes);
    return 0;
  } catch (const revo3::SdkError &error) {
    std::fprintf(stderr, "Revo3 error: %s\n", error.what());
    return 1;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Error: %s\n", error.what());
    return 1;
  }
}
