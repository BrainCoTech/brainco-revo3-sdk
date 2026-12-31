#include <revo3/revo3.hpp>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <future>
#include <iomanip>
#include <memory>
#include <mutex>
#include <set>
#include <sstream>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <string>

namespace {

long parse_positive(const char *value, const char *option) {
  char *end = nullptr;
  const auto parsed = std::strtol(value, &end, 10);
  if (value[0] == '\0' || end == value || *end != '\0' || parsed <= 0) {
    throw std::invalid_argument(std::string(option) + " must be positive");
  }
  return parsed;
}

std::uint8_t parse_slave_id(const char *value) {
  char *end = nullptr;
  const auto parsed = std::strtoul(value, &end, 0);
  if (value[0] == '\0' || end == value || *end != '\0' || parsed > 255) {
    throw std::invalid_argument("--slave-id must fit in uint8");
  }
  return static_cast<std::uint8_t>(parsed);
}

const char *require_value(int argc, char **argv, int &index,
                          const char *option) {
  if (index + 1 >= argc) {
    throw std::invalid_argument(std::string(option) + " requires a value");
  }
  return argv[++index];
}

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

static const char *sample_name(revo3::TouchSampleState state) {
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


float checked(float value) {
  if (!std::isfinite(value)) throw std::runtime_error("Non-finite sample");
  return value;
}

void timestamp(std::ostream &out, const CRevo3SampleTimestamp &ts) {
  out << R"({"clock":")"
      << (ts.clock == TIMESTAMP_CLOCK_UNIX_REALTIME ? "UnixRealtime" : "ProcessMonotonic")
      << R"(","sec":)" << ts.sec << R"(,"nsec":)" << ts.nsec << '}';
}

void encode(std::ostream &out, const revo3::HandState &f, std::size_t n) {
  out << R"({"topic":"state","timestamp":)";
  timestamp(out, f.timestamp);
  out << R"(,"positions_deg":)";
  array(out, f.motors.positions_deg, n);
  out << R"(,"velocities_rpm":)";
  array(out, f.motors.velocities_rpm, n);
  out << R"(,"currents_ma":)";
  array(out, f.motors.currents_ma, n);
  out << R"(,"operating_states":)";
  array(out, f.motors.operating_states, n);
  out << '}';
}

void encode(std::ostream &out, const revo3::HealthSnapshot &f, std::size_t n) {
  const char *safety[] = {"Unknown", "Operational", "RecoveryRequired", "Faulted"};
  out << R"({"topic":"health","observed_at":)";
  timestamp(out, f.observed_at);
  out << R"(,"safety_state":")" << safety[f.safety_state < 4 ? f.safety_state : 0]
      << R"(","system_state":)" << +f.system_state << R"(,"error_code":)" << +f.system_error_code
      << R"(,"faulted_motor_count":)" << f.faulted_motor_count << R"(,"motor_fault_codes":)";
  array(out, f.motor_fault_codes, n);
  out << R"(,"current_ma":)" << f.current_ma << R"(,"voltage_v":)" << checked(f.voltage_v)
      << R"(,"power_w":)" << checked(f.power_w) << R"(,"temperature_c":)" << f.temperature_c << '}';
}

void encode(std::ostream &out, const revo3::TouchFrame &f, std::size_t) {
  out << R"({"topic":"touch","timestamp":)";
  timestamp(out, f.timestamp);
  out << R"(,"sequence":)" << f.sequence << R"(,"modules":[)";
  bool first = true;
  for (const auto &m : f.modules) {
    if (!first) out << ',';
    first = false;
    out << R"({"layout_id":)";
    json_string(out, m.layout_id);
    out << R"(,"module_id":)" << m.module_id << R"(,"region":")" << region_name(m.region)
        << R"(","region_index":)" << +m.region_index
        << R"(,"sample_state":")" << sample_name(m.sample_state) << R"(","points":)";
    if (m.points.empty()) out << "null";
    else array(out, m.points, m.points.size());
    out << R"(,"regional_forces_mn":)";
    if (m.has_regional_forces) array(out, m.regional_forces_mn, m.regional_forces_mn.size());
    else out << "null";
    out << R"(,"resultant_force_mn":)";
    if (m.has_resultant_force) out << checked(m.resultant_force_mn);
    else out << "null";
    out << R"(,"force3d":)";
    if (m.has_force3d)
      out << R"({"x":)" << checked(m.force3d.x) << R"(,"y":)" << checked(m.force3d.y)
          << R"(,"z":)" << checked(m.force3d.z) << '}';
    else out << "null";
    out << R"(,"torque2d":)";
    if (m.has_torque2d)
      out << R"({"x":)" << checked(m.torque2d.x) << R"(,"y":)" << checked(m.torque2d.y) << '}';
    else out << "null";
    out << R"(,"diagnostics":)";
    if (m.has_diagnostics)
      out << R"({"module_status_raw":)" << m.diagnostics.module_status_raw
          << R"(,"sensor_fault_code_raw":)" << m.diagnostics.sensor_fault_code_raw << '}';
    else out << "null";
    out << '}';
  }
  out << "]}";
}

void show(const revo3::HandState &f) {
  std::printf("State timestamp=%lld.%09lld J0=%.2f degree\n", static_cast<long long>(f.timestamp.sec),
              static_cast<long long>(f.timestamp.nsec), f.motors.positions_deg[0]);
}
void show(const revo3::TouchFrame &f) {
  const auto force = std::count_if(f.modules.begin(), f.modules.end(), [](const auto &m) {
    return m.has_force3d || m.has_torque2d || m.has_resultant_force;
  });
  std::printf("Touch sequence=%llu modules=%zu force_modules=%zu\n",
              static_cast<unsigned long long>(f.sequence), f.modules.size(), static_cast<std::size_t>(force));
}
void show(const revo3::HealthSnapshot &f) {
  std::printf("Health safety=%u system=%u error=%u faulted_motors=%u voltage=%.2f V\n",
              f.safety_state, f.system_state, f.system_error_code, f.faulted_motor_count, f.voltage_v);
}

std::chrono::milliseconds duration_ms(const std::string &arg, const char *value) {
  std::size_t end;
  double ms = std::stod(value, &end);
  if (arg != "--period-ms" && arg != "--health-period-ms") ms *= 1000;
  if (end != std::strlen(value) || !std::isfinite(ms) || ms <= 0 || ms > std::numeric_limits<int>::max())
    throw std::invalid_argument("Invalid duration: " + arg);
  return std::chrono::milliseconds(std::max(1LL, std::llround(ms)));
}
template <class Subscription>
void report_stats(const std::string &, const Subscription &) {}

template <class Sample, class Raw>
void report_stats(const std::string &topic, const revo3::FeedbackStream<Sample, Raw> &stream) {
  const auto stats = stream.stats();
  std::printf("%s stream: samples=%llu failures=%llu missed=%llu rate=%.2f Hz age=%llu us\n",
              topic.c_str(), static_cast<unsigned long long>(stats.samples),
              static_cast<unsigned long long>(stats.failures),
              static_cast<unsigned long long>(stats.missed_periods), stats.rate_millihz / 1000.0,
              static_cast<unsigned long long>(stats.age_us));
}
}  // namespace

int main(int argc, char **argv) {
  using namespace std::chrono;
  try {
    revo3::DiscoveryOptions discovery;
    auto period = 20ms, health_period = 1000ms, timeout = 5000ms;
    int count = 3;
    std::string output;
    bool stream = false;
    std::set<std::string> topics{"state", "touch", "health"};
    for (int i = 1; i < argc; ++i) {
      const std::string arg = argv[i];
      if (arg == "--help" || arg == "-h") {
        std::printf("Usage: %s [--port NAME] [--slave-id ID] [--topics state touch health] "
                    "[--period SEC | --period-ms MS] [--health-period SEC | --health-period-ms MS] "
                    "[--stream] [--timeout SEC] [--count N] [--output NEW.jsonl]\n"
                    "Count applies per topic. Timeout is checked when synchronous next() returns.\n", argv[0]);
        return 0;
      }
      if (arg == "--stream") {
        stream = true;
        continue;
      }
      if (arg == "--topics") {
        topics.clear();
        while (i + 1 < argc && argv[i+1][0] != '-') {
          const std::string topic = argv[++i];
          if (topic != "state" && topic != "health" && topic != "touch")
            throw std::invalid_argument("Unknown topic: " + topic);
          topics.insert(topic);
        }
        if (topics.empty()) throw std::invalid_argument("--topics requires at least one topic");
        continue;
      }
      const auto value = require_value(argc, argv, i, arg.c_str());
      if (arg == "--port") discovery.port = value;
      else if (arg == "--slave-id") discovery.slave_id = parse_slave_id(value);
      else if (arg == "--output") output = value;
      else if (arg == "--period" || arg == "--period-ms") period = duration_ms(arg, value);
      else if (arg == "--health-period" || arg == "--health-period-ms") health_period = duration_ms(arg, value);
      else if (arg == "--timeout") timeout = duration_ms(arg, value);
      else if (arg == "--count") {
        const auto n = parse_positive(value, "--count");
        if (n > std::numeric_limits<int>::max()) throw std::invalid_argument("Count too large");
        count = static_cast<int>(n);
      } else throw std::invalid_argument("Unknown option: " + arg);
    }

    revo3::init_logging(LOG_LEVEL_INFO, true);
    revo3::Manager manager;
    auto hand = manager.connect_auto(discovery);
    const auto layout = hand.joint_layout();
    if (!layout || !layout->joint_count || layout->joint_count > REVO3_DEVICE_CONFIG_JOINT_COUNT)
      throw std::runtime_error("Invalid joint layout");
    if (topics.count("touch")) {
      try {
        if (hand.touch().layout().modules.empty()) topics.erase("touch");
      } catch (const revo3::SdkError &error) {
        if (error.code() != revo3::SdkErrorCode::UnsupportedCapability) throw;
        topics.erase("touch");
      }
      if (!topics.count("touch")) std::puts("Skipping touch: no touch layout available.");
    }
    if (topics.empty()) throw std::runtime_error("No selected topics are available");
    std::unique_ptr<std::FILE, decltype(&std::fclose)> file(nullptr, std::fclose);
    if (!output.empty()) {
      file.reset(std::fopen(output.c_str(), "wx"));
      if (!file) throw std::runtime_error("Cannot create new file: " + output);
    }
    std::mutex lock;
    std::atomic<bool> stop{false};
    std::vector<std::future<void>> readers;
    auto start = [&](std::string topic, auto subscription) {
      readers.push_back(std::async(std::launch::async, [&, topic, subscription = std::move(subscription)]() mutable {
        int collected = 0;
        try {
          while (collected < count && !stop) {
            const auto before = steady_clock::now();
            const auto frame = subscription.next();
            if (steady_clock::now() - before > timeout) throw std::runtime_error("Frame timeout");
            std::lock_guard<std::mutex> guard(lock);
            if (stop) break;
            if (file) {
              std::ostringstream line;
              line << std::setprecision(std::numeric_limits<float>::max_digits10);
              encode(line, frame, layout->joint_count);
              if (std::fprintf(file.get(), "%s\n", line.str().c_str()) < 0 || std::fflush(file.get()) != 0)
                throw std::runtime_error("JSONL write failed");
            } else show(frame);
            ++collected;
          }
        } catch (const std::exception &e) {
          stop = true;
          subscription.close();
          throw std::runtime_error(topic + " frame " + std::to_string(collected + 1) + ": " + e.what());
        }
        report_stats(topic, subscription);
        subscription.close();
        std::printf("Frames collected: %s=%d\n", topic.c_str(), collected);
      }));
    };
    auto subscribe = [&](const char *topic, const auto &domain, auto interval) {
      if (!topics.count(topic)) return;
      if (stream) start(topic, domain.start_stream(interval));
      else start(topic, domain.subscribe(interval));
    };
    subscribe("state", hand.state(), period);
    subscribe("touch", hand.touch(), period);
    subscribe("health", hand.health(), health_period);
    for (auto &reader : readers) reader.get();
    if (file && std::fclose(file.release()) != 0) throw std::runtime_error("JSONL close failed");
    if (output.empty()) {
      const auto stats = hand.statistics();
      std::printf("RuntimeStatistics: state_reads=%llu touch_reads=%llu failed_operations=%llu\n",
                  static_cast<unsigned long long>(stats.state_reads),
                  static_cast<unsigned long long>(stats.touch_reads),
                  static_cast<unsigned long long>(stats.failed_operations));
    }
    return 0;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "Error: %s\n", error.what());
    return 1;
  }
}
