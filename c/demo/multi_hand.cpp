#include <revo3/revo3.hpp>

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <map>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

int main(int argc, char **argv) {
  revo3::init_logging(LOG_LEVEL_INFO, true);
  try {
    revo3::DiscoveryOptions options;
    options.scan_all = true;
    std::string left_sn, right_sn;
    for (int index = 1; index < argc; ++index) {
      if (std::strcmp(argv[index], "--help") == 0 ||
          std::strcmp(argv[index], "-h") == 0) {
        std::printf("Usage: %s [--port NAME] [--left-sn SN] [--right-sn SN]\n", argv[0]);
        return 0;
      }
      const std::string arg = argv[index];
      if (++index >= argc) throw std::invalid_argument("Missing value for " + arg);
      if (arg == "--port") options.port = argv[index];
      else if (arg == "--left-sn") left_sn = argv[index];
      else if (arg == "--right-sn") right_sn = argv[index];
      else throw std::invalid_argument("Unknown argument " + arg);
    }
    revo3::Manager manager;
    const auto detected = manager.discover(options);
    if (detected.empty()) {
      std::fprintf(stderr, "No Revo3 hands found\n");
      return 2;
    }

    std::map<std::pair<int, std::string>, std::vector<revo3::DetectedDevice>> groups;
    for (const auto &device : detected) {
      groups[{static_cast<int>(device.protocol_type), device.port_name}].push_back(device);
    }
    std::vector<revo3::DetectedDevice> selected;
    for (const auto &entry : groups) {
      for (const auto &first : entry.second) {
        if (!left_sn.empty() && left_sn != first.serial_number) continue;
        for (const auto &second : entry.second) {
          if (!right_sn.empty() && right_sn != second.serial_number) continue;
          if (first.slave_id == second.slave_id) continue;
          if (!first.serial_number.empty() && first.serial_number == second.serial_number) continue;
          selected = {first, second};
          break;
        }
        if (!selected.empty()) break;
      }
      if (!selected.empty()) break;
    }
    if (selected.empty())
      throw std::runtime_error("Need two distinct hands matching the requested SNs on the same transport port");
    auto hands = manager.connect_all(selected);
    if (hands.size() != 2) throw std::runtime_error("Expected two connections");
    for (std::size_t index = 0; index < hands.size(); ++index) {
      const auto info = hands[index].device_info();
      const auto &requested = index == 0 ? left_sn : right_sn;
      if (!requested.empty() && requested != info.serial_number)
        throw std::runtime_error("Connected serial number mismatch");
      const auto state = hands[index].state().snapshot();
      std::printf("J0=%.2f deg ", state.motors.positions_deg[0]);
      std::printf("Hand %zu: SN=%s port=%s slave=%u\n", index,
                  info.serial_number.c_str(), selected[index].port_name.c_str(),
                  selected[index].slave_id);
    }

    if (hands.size() > 1) {
      hands.front().close();
      const auto state = hands[1].state().snapshot();
      std::printf("Closed Hand 0; Hand 1 still reads J0=%.2f degree\n",
                  state.motors.positions_deg[0]);
    }
    return 0;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Error: %s\n", error.what());
    return 1;
  }
}
