#include <revo3/revo3.hpp>

#include <chrono>
#include <cctype>
#include <map>
#include <numeric>
#include <algorithm>
#include <cmath>
#include <thread>
#include <sstream>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

struct Options {
  revo3::DiscoveryOptions discovery;
  int count = 30;
  double interval = 0.1;
  std::vector<std::uint8_t> ids;
  bool override_ultra_vision_touch = false;
  std::string layout = "auto";
  std::vector<std::uint16_t> point_counts;
};

const char *require_value(int argc, char **argv, int &index,
                          const char *option) {
  if (index + 1 >= argc) {
    throw std::invalid_argument(std::string(option) + " requires a value");
  }
  return argv[++index];
}

std::vector<std::uint16_t> parse_point_counts(const std::string &value) {
  std::vector<std::uint16_t> counts;
  std::size_t begin = 0;
  while (begin <= value.size()) {
    const auto end = value.find(',', begin);
    const auto item = value.substr(begin, end - begin);
    std::size_t consumed = 0;
    const auto count = std::stoul(item, &consumed, 0);
    if (item.empty() || consumed != item.size() || count > UINT16_MAX) {
      throw std::invalid_argument("invalid --point-counts value");
    }
    counts.push_back(static_cast<std::uint16_t>(count));
    if (end == std::string::npos) {
      break;
    }
    begin = end + 1;
  }

  return counts;
}

Options parse_options(int argc, char **argv) {
  Options options;
  for (int index = 1; index < argc; ++index) {
    const std::string argument = argv[index];
    if (argument == "--help" || argument == "-h") {
      std::printf(
          "Usage: %s [--port NAME] [--slave-id ID] [--count N] [--interval SEC] [--modules IDS] [--baudrate BPS] [--model ultra-vision-touch] "
          "[--layout auto|UF1|UF2|UF3|UT1|UT2|UV1|UV2|UV3|UV4] "
          "[--point-counts COUNTS]\n",
          argv[0]);
      std::exit(0);
    } else if (argument == "--port") {
      options.discovery.port = require_value(argc, argv, index, "--port");
    } else if (argument == "--modules") {
      const std::string list = require_value(argc, argv, index, "--modules");
      if (list.empty() || list.back() == ',') throw std::invalid_argument("Invalid module list");
      std::istringstream stream(list);
      std::string item;
      while (std::getline(stream, item, ',')) {
        std::size_t end;
        int id = std::stoi(item, &end, 0);
        if (end != item.size() || id < 0 || id > 10 ||
            std::find(options.ids.begin(), options.ids.end(), id) != options.ids.end())
          throw std::invalid_argument("Use unique module IDs in 0..10");
        options.ids.push_back(id);
      }
    } else if (argument == "--count" || argument == "--interval" ||
               argument == "--slave-id" || argument == "--baudrate") {
      const std::string value = require_value(argc, argv, index, argument.c_str());
      std::size_t end;
      if (argument == "--interval") options.interval = std::stod(value, &end);
      else if (argument == "--count") options.count = std::stoi(value, &end);
      else if (argument == "--baudrate") {
        int rate = std::stoi(value, &end);
        if (rate != 1000000 && rate != 2000000 && rate != 3000000 && rate != 5000000)
          throw std::invalid_argument("Unsupported baud rate");
        options.discovery.modbus_baudrate = rate;
      } else {
        int id = std::stoi(value, &end, 0);
        if (id < 1 || id > 255) throw std::invalid_argument("Invalid slave ID");
        options.discovery.slave_id = id;
      }
      if (end != value.size() || options.count < 1 || !std::isfinite(options.interval) || options.interval < 0)
        throw std::invalid_argument("Invalid " + argument);
    } else if (argument == "--model") {
      const std::string value = require_value(argc, argv, index, "--model");
      if (value != "ultra-vision-touch") {
        throw std::invalid_argument("--model must be ultra-vision-touch");
      }
      options.override_ultra_vision_touch = true;
    } else if (argument == "--layout") {
      options.layout = require_value(argc, argv, index, "--layout");
      if (options.layout != "auto")
        std::transform(options.layout.begin(),options.layout.end(),options.layout.begin(),
          [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
      if (options.layout == "AUTO") options.layout = "auto";
      if (options.layout != "auto" && options.layout != "UF1" && options.layout != "UF2" &&
          options.layout != "UF3" && options.layout != "UT1" && options.layout != "UT2" &&
          options.layout != "UV1" && options.layout != "UV2" && options.layout != "UV3" && options.layout != "UV4") {
        throw std::invalid_argument("--layout must be auto or a supported three-character product code");
      }
    } else if (argument == "--point-counts") {
      options.point_counts = parse_point_counts(
          require_value(argc, argv, index, "--point-counts"));
    } else if (!argument.empty() && argument.front() != '-') {
      options.discovery.port = argument;
    } else {
      throw std::invalid_argument("unknown option: " + argument);
    }
  }

  if (options.override_ultra_vision_touch &&
      (options.layout.rfind("UF", 0) == 0 || options.layout.rfind("UT", 0) == 0)) {
    throw std::invalid_argument("--model ultra-vision-touch conflicts with the selected product code");
  }
  return options;
}

std::vector<revo3::TouchModuleConfig> build_manual_modules(
    const std::string &product, const std::vector<std::uint16_t> &counts) {
  if (product == "auto") {
    if (!counts.empty()) throw std::invalid_argument("--point-counts requires a product code");
    return {};
  }
  const bool all_arrays = product == "UT1" || product == "UT2";
  const bool force_tips = product == "UF1" || product == "UF2" || product == "UF3";
  const std::size_t expected = product == "UF1" ? 0 : all_arrays ? 11 : 6;
  if (counts.size() != expected ||
      std::any_of(counts.begin(), counts.end(), [](auto n) { return n == 0 || n > 200; })) {
    throw std::invalid_argument("Supply verified counts in finger order, then palm (11 for UT1/UT2, 6 for UF2/UF3/UV1–UV4, none for UF1)");
  }
  std::vector<revo3::TouchModuleConfig> result;
  for (std::uint8_t i=0;i<5;++i) {
    if (all_arrays || force_tips)
      result.push_back({revo3::TouchRegion::Fingertip,i,
        static_cast<std::uint16_t>(all_arrays ? counts[2*i] : product=="UF3" ? 48 : 0)});
    if (product!="UF1")
      result.push_back({revo3::TouchRegion::FingerPad,i,counts[all_arrays ? 2*i+1 : i]});
  }
  if (product!="UF1") result.push_back({revo3::TouchRegion::Palm,0,counts.back()});
  return result;
}

using ArrayUnits = std::map<std::uint16_t, std::string>;

const char *sample_state_name(revo3::TouchSampleState state) {
  using State = revo3::TouchSampleState;
  switch (state) {
    case State::Valid: return "Valid";
    case State::Disabled: return "Disabled";
    case State::NotSampled: return "NotSampled";
    case State::ReadFailed: return "ReadFailed";
    case State::Unavailable: return "Unavailable";
    case State::WarmingUp: return "WarmingUp";
    case State::SensorFault: return "SensorFault";
  }
  return "Unknown";
}

std::string describe_module(const revo3::TouchModuleData &m, const ArrayUnits &units) {
  std::ostringstream out;
  out << "Module " << m.module_id << " ";
  if (m.region == revo3::TouchRegion::Palm) {
    out << "Palm";
  } else {
    static constexpr const char *fingers[] = {"Thumb", "Index", "Middle", "Ring", "Pinky"};
    if (m.region_index < 5) out << fingers[m.region_index];
    else out << "Finger" << static_cast<unsigned>(m.region_index);
    out << (m.region == revo3::TouchRegion::Fingertip ? "Tip" : "Pad");
  }
  out << " state=" << sample_state_name(m.sample_state);
  if (m.has_diagnostics) {
    out << " status=" << m.diagnostics.module_status_raw
        << " fault=" << m.diagnostics.sensor_fault_code_raw;
  }
  if (m.sample_state != revo3::TouchSampleState::Valid) return out.str();

  if (m.has_force3d)
    out << " Fx=" << m.force3d.x << " Fy=" << m.force3d.y << " Fz=" << m.force3d.z << " mN";
  if (m.has_torque2d)
    out << " Mx=" << m.torque2d.x << " My=" << m.torque2d.y << " Nm";
  if (m.has_resultant_force) out << " Fn=" << m.resultant_force_mn << " mN";
  if (m.has_regional_forces) {
    out << " regional_forces(mN)=";
    for (auto force : m.regional_forces_mn) out << ' ' << force;
  }
  if (!m.points.empty()) {
    const auto bounds = std::minmax_element(m.points.begin(), m.points.end());
    const auto unit = units.find(m.module_id);
    out << " points=" << m.points.size() << " (" << (unit == units.end() ? "raw" : unit->second)
        << ") min=" << *bounds.first << " max=" << *bounds.second
        << " sum=" << std::accumulate(m.points.begin(), m.points.end(), std::uint64_t{0})
        << " non-zero=" << std::count_if(m.points.begin(), m.points.end(), [](auto p) { return p != 0; });
  }
  return out.str();
}

}  // namespace

int main(int argc, char **argv) {
  revo3::init_logging(LOG_LEVEL_INFO, true);
  using namespace std::chrono_literals;

  try {
    const auto options = parse_options(argc, argv);
    const auto modules = build_manual_modules(options.layout, options.point_counts);

    revo3::Manager manager;
    auto devices = manager.discover(options.discovery);
    if (devices.empty()) {
      throw revo3::SdkError("no Revo3 hand found");
    }
    auto detected = devices.front();
    if (options.override_ultra_vision_touch || options.layout.rfind("UV",0)==0) {
      detected.model =
          static_cast<Revo3Model>(REVO3_MODEL_ULTRA_VISION_TOUCH);
    }
    if (options.layout.rfind("UF",0)==0 || options.layout.rfind("UT",0)==0)
      detected.model = static_cast<Revo3Model>(REVO3_MODEL_ULTRA_TOUCH);
    auto hand = manager.connect(detected);

    auto touch = hand.touch();
    if (options.layout != "auto") {
      touch.set_layout(options.layout, modules);
      std::printf("Applied manual touch layout override: %s\n",
                  options.layout.c_str());
    }
    const auto product = hand.device_info().product_code;
    std::printf("Product: %s\n", product.empty() ? "unknown" : product.c_str());
    const auto region_name = [](revo3::TouchRegion region) {
      if (region == revo3::TouchRegion::Palm) return "Palm";
      if (region == revo3::TouchRegion::Fingertip) return "Fingertip";
      if (region == revo3::TouchRegion::FingerPad) return "FingerPad";
      return "Unknown";
    };
    const auto layout = touch.layout();
    std::printf("Touch modules: %zu regions=%zu\n", layout.modules.size(),
                layout.regions.size());
    for (const auto &region : layout.regions) {
      std::printf("  region=%s modules=%zu module_ids:",
                  region_name(region.region),
                  region.module_ids.size());
      for (const auto module_id : region.module_ids) {
        std::printf(" %u", module_id);
      }
      std::printf("\n");
    }
    bool has_pressure_array = false;
    ArrayUnits units;
    for (const auto &module : layout.modules) {
      std::printf("  module=%u region=%s[%u] points=%u signals=[",
                  module.module_id, region_name(module.region),
                  module.region_index, module.point_count);
      const char *separator = "";
      for (auto signal : module.signals) {
        const char *name = "Unknown";
        switch (signal) {
          case revo3::TouchSignal::TouchPoint: name = "TouchPoint"; break;
          case revo3::TouchSignal::Force3D: name = "Force3D"; break;
          case revo3::TouchSignal::Torque2D: name = "Torque2D"; break;
          case revo3::TouchSignal::ResultantForce: name = "ResultantForce"; break;
        }
        std::printf("%s%s", separator, name);
        separator = ", ";
      }
      std::puts("]");
      const bool pressure = module.read_mode_available;
      has_pressure_array |= pressure;
      if (module.value_mode_available) {
        const auto mode = touch.value_mode(module.module_id);
        units[module.module_id] = mode == revo3::TouchValueMode::Force ? "mN" : "ADC";
        std::printf("    point unit: %s\n", units.at(module.module_id).c_str());
      }
    }
    std::printf("Enabled mask: 0x%04x\n", touch.enabled_mask());
    if (has_pressure_array) {
      std::printf("Read mode: %s\n", touch.read_mode() == revo3::TouchReadMode::PointArray
                                      ? "PointArray" : "LegacyForceSummary");
    }

    for (const auto id : options.ids)
      if (std::none_of(layout.modules.begin(), layout.modules.end(),
                       [id](const auto &m) { return m.module_id == id; }))
        throw std::invalid_argument("Requested module is absent from this layout");
    if (options.ids.size() == 1) {
      const auto single = touch.module_snapshot(options.ids.front());
      std::printf("Single-module snapshot: module=%u state=%u\n", single.module_id,
                  static_cast<unsigned>(single.sample_state));
    }
    for (int index = 0; index < options.count; ++index) {
      const auto frame = options.ids.empty() ? touch.snapshot() : touch.snapshot(options.ids);
      std::printf("Frame %llu: modules=%zu\n", static_cast<unsigned long long>(frame.sequence),
                  frame.modules.size());
      for (const auto &m : frame.modules) {
        std::puts(describe_module(m, units).c_str());
      }
      if (index + 1 < options.count)
        std::this_thread::sleep_for(std::chrono::duration<double>(options.interval));
    }

    const auto statistics = hand.statistics();
    std::printf("Runtime statistics: touch_reads=%llu failed_operations=%llu\n",
                static_cast<unsigned long long>(statistics.touch_reads),
                static_cast<unsigned long long>(statistics.failed_operations));
    return 0;
  } catch (const revo3::SdkError &error) {
    std::fprintf(stderr, "Revo3 error: %s\n", error.what());
    return 1;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Error: %s\n", error.what());
    return 1;
  }
}
