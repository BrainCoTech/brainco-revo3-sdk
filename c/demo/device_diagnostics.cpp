#include <revo3/revo3.hpp>

#include <chrono>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>

namespace {
using namespace std::chrono;

void json_string(std::ostream &out, const std::string &value) {
  out << '"';
  for (unsigned char ch : value) {
    if (ch < 32) {
      out << "\\u00" << std::hex << std::setw(2) << std::setfill('0') << +ch
          << std::dec;
    } else {
      if (ch == '"' || ch == '\\') out << '\\';
      out << static_cast<char>(ch);
    }
  }
  out << '"';
}

template <typename Values>
void array(std::ostream &out, const Values &values, std::size_t count) {
  out << '[';
  for (std::size_t i = 0; i < count; ++i) {
    if (!std::isfinite(values[i])) throw std::runtime_error("Non-finite sample");
    if (i) out << ',';
    out << values[i];
  }
  out << ']';
}

const char *region_name(revo3::TouchRegion region) {
  switch (region) {
    case revo3::TouchRegion::Fingertip: return "Fingertip";
    case revo3::TouchRegion::FingerPad: return "FingerPad";
    case revo3::TouchRegion::Palm: return "Palm";
  }
  return "Unknown";
}

const char *signal_name(revo3::TouchSignal signal) {
  switch (signal) {
    case revo3::TouchSignal::TouchPoint: return "TouchPoint";
    case revo3::TouchSignal::Force3D: return "Force3D";
    case revo3::TouchSignal::Torque2D: return "Torque2D";
    case revo3::TouchSignal::ResultantForce: return "ResultantForce";
  }
  return "Unknown";
}

void write_frame(std::ostream &out, const revo3::HandState &state,
                 const revo3::HealthSnapshot &health, const std::string &serial,
                 const revo3::JointLayout &layout, revo3::Hand *inspect) {
  const auto n = layout.joint_count;
  const auto &ts = state.timestamp;
  const char *safety[] = {"Unknown", "Operational", "RecoveryRequired", "Faulted"};
  out << std::setprecision(std::numeric_limits<float>::max_digits10)
      << R"({"schema":"brainco.revo3.recording.v1","host_time_ns":)"
      << duration_cast<nanoseconds>(system_clock::now().time_since_epoch()).count()
      << R"(,"serial_number":)";
  json_string(out, serial);
  out << R"(,"positions_degree":)";
  array(out, state.motors.positions_deg, n);
  out << R"(,"velocities_rpm":)";
  array(out, state.motors.velocities_rpm, n);
  out << R"(,"currents_ma":)";
  array(out, state.motors.currents_ma, n);
  out << R"(,"motor_fault_codes":)";
  array(out, health.motor_fault_codes, n);
  out << R"(,"received_at":{"clock":"TimestampClock.)"
      << (ts.clock == TIMESTAMP_CLOCK_UNIX_REALTIME ? "UnixRealtime" : "ProcessMonotonic")
      << R"(","sec":)" << ts.sec << R"(,"nsec":)" << ts.nsec
      << R"(},"system_state":)" << +health.system_state
      << R"(,"system_error_code":)" << +health.system_error_code
      << R"(,"safety_state":")"
      << safety[health.safety_state < 4 ? health.safety_state : 0] << '"';
  if (inspect) {
    out << R"(,"firmware":)";
    json_string(out, inspect->firmware_info().controller_firmware_version);
    out << R"(,"joint_layout":)";
    json_string(out, layout.layout_id);
    out << R"(,"touch_layout":)";
    try {
      const auto touch = inspect->touch().layout();
      out << R"({"regions":[)";
      for (std::size_t i = 0; i < touch.regions.size(); ++i) {
        const auto &region = touch.regions[i];
        if (i) out << ',';
        out << R"({"region":)" << std::quoted(region_name(region.region))
            << R"(,"module_ids":)";
        array(out, region.module_ids, region.module_ids.size());
        out << '}';
      }
      out << R"(],"modules":[)";
      bool first = true;
      for (const auto &module : touch.modules) {
        if (!first) out << ',';
        first = false;
        out << R"({"module_id":)" << module.module_id
            << R"(,"region":)" << std::quoted(region_name(module.region))
            << R"(,"region_index":)" << +module.region_index << R"(,"signals":[)";
        for (std::size_t i = 0; i < module.signals.size(); ++i) {
          if (i) out << ',';
          out << std::quoted(signal_name(module.signals[i]));
        }
        out << ']' << R"(,"point_count":)" << module.point_count << R"(,"layout_id":)";
        json_string(out, module.layout_id);
        out << '}';
      }
      out << "]}";
    } catch (const revo3::SdkError &e) {
      if (e.code() != revo3::SdkErrorCode::UnsupportedCapability) throw;
      out << "null";
    }
  }
  out << "}\n";
}

double positive(const std::string &value) {
  std::size_t end;
  const double parsed = std::stod(value, &end);
  if (end != value.size() || !std::isfinite(parsed) || parsed <= 0)
    throw std::invalid_argument("Expected a finite positive number");
  return parsed;
}
}  // namespace

int main(int argc, char **argv) {
  try {
    revo3::DiscoveryOptions discovery;
    std::string command, path;
    double seconds_to_record = 10, rate = 20;
    for (int i = 1; i < argc; ++i) {
      const std::string arg = argv[i];
      auto next = [&]() -> std::string {
        if (++i >= argc) throw std::invalid_argument("Missing value after " + arg);
        return argv[i];
      };
      if (arg == "--help" || arg == "-h") {
        std::cout << "Usage: device_diagnostics [--port NAME] [--slave-id ID] "
                     "inspect | record FILE [--duration SEC] [--rate HZ] | replay FILE\n"
                     "Replay prints JSONL records offline. Use Python for ZIP bundles.\n";
        return 0;
      } else if (arg == "--port" && command.empty()) {
        discovery.port = next();
      } else if (arg == "--slave-id" && command.empty()) {
        const auto value = next();
        std::size_t end;
        const auto id = std::stoul(value, &end, 0);
        if (end != value.size() || id > 255) throw std::invalid_argument("Invalid slave ID");
        discovery.slave_id = static_cast<std::uint8_t>(id);
      } else if (command.empty() && (arg == "inspect" || arg == "record" || arg == "replay")) {
        command = arg;
        if (arg != "inspect") {
          if (i + 1 < argc && (std::string(argv[i + 1]) == "--help" ||
                               std::string(argv[i + 1]) == "-h")) continue;
          path = next();
          if (path.empty() || path.front() == '-')
            throw std::invalid_argument("Expected a file path");
        }
      } else if (command == "record" && arg == "--duration") {
        seconds_to_record = positive(next());
      } else if (command == "record" && arg == "--rate") {
        rate = positive(next());
      } else {
        throw std::invalid_argument("Unexpected argument: " + arg);
      }
    }
    if (command.empty()) throw std::invalid_argument("Specify inspect, record or replay");
    if (command == "replay") {
      std::ifstream input(path);
      if (!input) throw std::runtime_error("Cannot open " + path);
      std::string line;
      while (std::getline(input, line)) std::cout << line << '\n';
      if (!input.eof() || !std::cout) throw std::runtime_error("Replay I/O failure");
      return 0;
    }
    const double interval = 1000 / rate;
    if (interval < 1 || interval > std::numeric_limits<int>::max())
      throw std::invalid_argument("Rate outside supported millisecond range");
    revo3::Manager manager;
    auto hand = manager.connect_auto(discovery);
    const auto layout = hand.joint_layout();
    if (!layout || !layout->joint_count || layout->joint_count > REVO3_DEVICE_CONFIG_JOINT_COUNT)
      throw std::runtime_error("Invalid joint layout");
    const auto serial = hand.device_info().serial_number;
    if (command == "inspect") {
      const auto frame = hand.state().snapshot();
      write_frame(std::cout, frame, hand.health().snapshot(), serial, *layout, &hand);
      return 0;
    }
    std::ofstream output(path);
    if (!output) throw std::runtime_error("Cannot open " + path);
    output.exceptions(std::ios::badbit | std::ios::failbit);
    const auto period = milliseconds(std::llround(interval));
    auto subscription = hand.state().subscribe(period);
    const auto start = steady_clock::now();
    const auto limit = duration<double>(seconds_to_record);
    do {
      const auto frame = subscription.next();
      write_frame(output, frame, hand.health().snapshot(), serial, *layout, nullptr);
    } while (steady_clock::now() - start + period < limit);
    subscription.close();
    output.close();
    return 0;
  } catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
  }
}
