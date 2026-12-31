#pragma once
#include <array>
#include <exception>
#include <cstdio>
#include <memory>
#include <optional>
#include <revo3/revo3.hpp>
#include "teaching_mode_check.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <map>
#include <numeric>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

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

namespace benchmark_detail {
inline std::vector<std::uint8_t> parse_touch_modules(const std::string &value) {
  std::vector<std::uint8_t> ids;
  std::size_t start = 0;
  while (true) {
    const auto comma = value.find(',', start);
    const auto field = value.substr(start, comma - start);
    if (field.empty() || field.find_first_not_of("0123456789") != std::string::npos)
      throw std::invalid_argument("Expected comma-separated decimal module IDs");
    const auto id = std::stoul(field);
    if (id > 255 || std::find(ids.begin(), ids.end(), id) != ids.end())
      throw std::invalid_argument("Use distinct module IDs in 0..255");
    ids.push_back(static_cast<std::uint8_t>(id));
    if (comma == std::string::npos) return ids;
    start = comma + 1;
  }
}

struct Recording {
  struct Row {
    double timestamp, write, read, touch, total;
    std::array<float, 21> feedback;
  };
  std::vector<Row> rows;
  std::unique_ptr<std::FILE, decltype(&std::fclose)> file{nullptr, std::fclose};
  std::size_t count = 0;
  int joints = 0;

  Recording(const std::string &path, int samples) {
    if (path.empty()) return;
    rows.resize(samples);
    file.reset(std::fopen(path.c_str(), "wx"));
    if (!file) throw std::runtime_error("Cannot create new CSV file");
  }

  void prepare(int joint_count) {
    if (!file) return;
    joints = joint_count;
    std::fprintf(file.get(), "timestamp_s,write_ms,read_ms,touch_ms,total_ms");
    for (int j = 0; j < joints; ++j)
      std::fprintf(file.get(), ",target_%d_deg,feedback_%d_deg", j, j);
    std::fputc('\n', file.get());
    if (std::ferror(file.get()) || std::fflush(file.get()) != 0)
      throw std::runtime_error("CSV header write failed");
  }

  void export_rows(const std::vector<float> &hold, bool read_state) {
    if (!file) return;
    for (std::size_t i = 0; i < count; ++i) {
      const auto &row = rows[i];
      std::fprintf(file.get(), "%.12g,%.12g,%.12g,%.12g,%.12g", row.timestamp, row.write, row.read, row.touch, row.total);
      for (int j = 0; j < joints; ++j) {
        std::fputc(',', file.get());
        if (!hold.empty()) std::fprintf(file.get(), "%.9g", hold[j]);
        std::fputc(',', file.get());
        if (read_state) std::fprintf(file.get(), "%.9g", row.feedback[j]);
      }
      std::fputc('\n', file.get());
    }
    const bool failed = std::ferror(file.get()) != 0;
    if (std::fclose(file.release()) != 0 || failed)
      throw std::runtime_error("CSV write failed");
  }
};

// Attempt every cleanup step even if an earlier close fails.
template <class Servo, class Hand, class Manager>
void finish(Servo &servo, Hand &hand, Manager &manager, Recording &recording,
            const std::vector<float> &hold, bool read_state) {
  std::exception_ptr failure;
  auto close = [&](auto &resource) {
    try {
      resource.close();
    } catch (...) {
      if (!failure) failure = std::current_exception();
    }
  };
  if (servo) close(*servo);
  close(hand);
  close(manager);
  recording.export_rows(hold, read_state);
  if (failure) std::rethrow_exception(failure);
}
}  // namespace benchmark_detail

inline int run_benchmark(int argc, char **argv, bool control) {
  using Clock = std::chrono::steady_clock;
  try {
    revo3::DiscoveryOptions options;
    std::string protocol;
    std::string csv_path;
    std::vector<std::uint8_t> selection;
    bool mit = false;
    bool write_only = false, touch_only = false;
    int samples = control ? 100 : 500, timeout_ms = 100;
    double rate = control ? 50 : 0;
    bool run = false, touch = false;
    for (int i = 1; i < argc; ++i) {
      const std::string key = argv[i];
      if (key == "--help" || key == "-h") {
        std::cout << "Usage: " << (control ? "control_benchmark --run [--control position|mit] [--write-only] [--command-timeout-ms 100]"
                                          : "read_benchmark [--touch-only]")
                  << " --port PORT --protocol rs485|canfd [--slave-id ID] [--samples N] [--rate HZ] [--touch] [--touch-modules IDS] [--csv FILE]\n"
                     "Use --rate 0 for unpaced I/O. CSV buffers samples in memory and exports to a new file after disconnect.\n";
        if (control) std::cout << "Servo uses the initial posture. MIT writes use zero gains. Check workspace and stop path.\n";
        return 0;
      }
      if (control && key == "--write-only") { write_only = true; continue; }
      if (!control && key == "--touch-only") { touch_only = true; continue; }
      if (control && key == "--run") { run = true; continue; }
      if (key == "--touch") { touch = true; continue; }
      if (++i >= argc) throw std::invalid_argument("Missing value for " + key);
      const std::string value = argv[i];
      if (key == "--csv") csv_path = value;
      else if (key == "--touch-modules") selection = benchmark_detail::parse_touch_modules(value);
      else if (control && key == "--control") {
        if (value != "position" && value != "mit") throw std::invalid_argument("Expected position or mit");
        mit = value == "mit";
      }
      else if (key == "--port") options.port = value;
      else if (key == "--protocol") protocol = value;
      else if (key == "--rate") {
        std::size_t end = 0;
        rate = std::stod(value, &end);
        if (end != value.size() || !std::isfinite(rate) || rate < 0)
          throw std::invalid_argument("Expected finite nonnegative rate");
      } else if (key == "--samples" || key == "--slave-id" || (control && key == "--command-timeout-ms")) {
        std::size_t end = 0;
        const int n = std::stoi(value, &end, key == "--slave-id" ? 0 : 10);
        if (end != value.size() || n < 1 || (key == "--slave-id" && n > 255))
          throw std::invalid_argument("Invalid " + key);
        if (key == "--samples") samples = n;
        else if (key == "--command-timeout-ms") timeout_ms = n;
        else options.slave_id = static_cast<std::uint8_t>(n);
      } else throw std::invalid_argument("Unexpected argument: " + key);
    }
    if (touch && (write_only || touch_only)) throw std::invalid_argument("Conflicting modes");
    if (write_only && !selection.empty()) throw std::invalid_argument("--touch-modules conflicts with --write-only");
    touch = touch || touch_only || !selection.empty();
    const bool read_state = !touch_only && !write_only;
    if (control && rate > 0 && 1000.0 / rate >= timeout_ms)
      throw std::invalid_argument("Target period must be shorter than the Servo timeout");
    if (control && !run) throw std::invalid_argument("Servo commands require --run");
    if (options.port.empty()) throw std::invalid_argument("--port is required");
    if (protocol == "rs485") options.protocol = revo3::ProtocolType::Modbus;
    else if (protocol == "canfd") options.protocol = revo3::ProtocolType::CanFd;
    else throw std::invalid_argument("Specify --protocol rs485 or canfd");

    std::vector<double> times;
    times.reserve(samples);
    benchmark_detail::Recording recording(csv_path, samples);
    revo3::Manager manager;
    auto hand = manager.connect_auto(options);
    const auto layout = hand.joint_layout();
    if (!layout || (layout->joint_count != 13 && layout->joint_count != 16 && layout->joint_count != 21))
      throw std::runtime_error("Invalid joint layout");
    const auto firmware = hand.firmware_info().controller_firmware_version;
    std::map<unsigned, std::map<std::string, int>> modules;
    const auto snapshot = [&] {
      return selection.empty() ? hand.touch().snapshot() : hand.touch().snapshot(selection);
    };
    if (touch) {
      for (const auto &module : hand.touch().layout().modules) {
        if (selection.empty() || std::find(selection.begin(), selection.end(), module.module_id) != selection.end())
          modules.try_emplace(module.module_id);
      }
      if (!selection.empty() && selection.size() != modules.size())
        throw std::invalid_argument("Selected module is outside the detected layout");
      if (snapshot().modules.empty())
        throw std::runtime_error("Touch data unavailable");
    }
    auto state = hand.state();
    std::vector<float> hold;
    if (control) {
      const auto config = hand.config().snapshot();
      const auto health = hand.health().snapshot();
      if (config.software_stop_enabled || revo3_example::teaching_mode_blocks_motion(config) ||
          health.system_state || health.system_error_code || health.faulted_motor_count ||
          health.safety_state >= 2)
        throw std::runtime_error("Check device health, stop and teaching flags");
      const auto initial = state.snapshot();
      const auto *positions = initial.motors.positions_deg;
      hold.assign(positions, positions + layout->joint_count);
      for (std::size_t i = 0; i < hold.size(); ++i) {
        const auto low = config.joint_min_position_deg[i], high = config.joint_max_position_deg[i];
        if (!std::isfinite(low) || !std::isfinite(high) || !std::isfinite(hold[i]) || low > high)
          throw std::runtime_error("Invalid position or limits at J" + std::to_string(i));
        const auto bounded = std::clamp(hold[i], low, high);
        if (bounded != hold[i]) {
          if (!mit || std::abs(hold[i] - bounded) > 0.1f)
            throw std::runtime_error("Initial position outside limits at J" + std::to_string(i));
          std::cerr << "J" << i << ": initial feedback " << hold[i] << " deg, using limit " << bounded << " deg\n";
          hold[i] = bounded;
        }
      }
    } else if (read_state) {
      state.snapshot();
    }
    if (mit && hand.motion().get_control_mode() != revo3::HandControlMode::Mit)
      throw std::runtime_error("MIT benchmark requires MIT mode");
    const std::vector<float> zeros(mit ? layout->joint_count : 0, 0.0f);
    recording.prepare(layout->joint_count);
    using Millis = std::chrono::duration<double, std::milli>;
    const auto period = std::chrono::duration<double>(rate ? 1 / rate : 0);
    double slot = 0;
    int overruns = 0;
    double write_ms = 0, read_ms = 0, touch_ms = 0;
    int failures = 0, misses = 0, writes = 0, reads = 0, touch_reads = 0;
    std::optional<revo3::ServoSession> servo;
    if (control) servo.emplace(hand.motion().open_servo(std::chrono::milliseconds(timeout_ms)));
    const auto start = Clock::now();
    for (int i = 0; i < samples; ++i) {
      const auto before = Clock::now();
      try {
        if (servo) {
          if (mit) servo->send_mit(hold, zeros, zeros, zeros, zeros);
          else servo->send_position(hold);
          ++writes;
        }
        const auto written = control ? Clock::now() : before;
        revo3::HandState feedback{};
        if (read_state) {
          feedback = state.snapshot();
          ++reads;
        }
        const auto read = read_state ? Clock::now() : written;
        auto end = read;
        if (touch) {
          const auto frame = snapshot();
          if (frame.modules.empty()) throw std::runtime_error("Empty touch frame");
          end = Clock::now();
          for (const auto &module : frame.modules)
            modules.try_emplace(module.module_id);
          for (auto &[id, counts] : modules) {
            const auto it = std::find_if(frame.modules.begin(), frame.modules.end(),
                                         [expected = id](const auto &module) { return module.module_id == expected; });
            ++counts[it == frame.modules.end() ? "Missing" : sample_name(it->sample_state)];
          }
          ++touch_reads;
        }
        times.push_back(Millis(end - before).count());
        write_ms += Millis(written - before).count();
        read_ms += Millis(read - written).count();
        touch_ms += Millis(end - read).count();
        if (recording.file) {
          auto &row = recording.rows[recording.count];
          row.timestamp = std::chrono::duration<double>((read_state ? read : end) - start).count();
          row.write = Millis(written - before).count();
          row.read = Millis(read - written).count();
          row.touch = Millis(end - read).count();
          row.total = times.back();
          if (read_state) std::copy_n(feedback.motors.positions_deg, recording.joints, row.feedback.begin());
          ++recording.count;
        }
        if (rate > 0) {
          if (end - before > period) ++overruns;
          const auto deadline = start + std::chrono::duration<double>(++slot / rate);
          if (end > deadline) {
            ++misses;
            // Skip elapsed slots without queuing catch-up commands.
            slot = std::floor(std::chrono::duration<double>(end - start).count() * rate);
          } else {
            std::this_thread::sleep_until(deadline);
          }
        }
      } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        if (++failures >= 3 || control) break;
        if (rate > 0) {
          slot = std::max(slot + 1, std::floor(std::chrono::duration<double>(Clock::now() - start).count() * rate));
          std::this_thread::sleep_until(start + std::chrono::duration<double>(slot / rate));
        }
      }
    }
    const double elapsed = std::chrono::duration<double>(Clock::now() - start).count();
    benchmark_detail::finish(servo, hand, manager, recording, hold, read_state);
    std::sort(times.begin(), times.end());
    std::cout << std::setprecision(10)
              << "{\"sdk\":" << std::quoted(revo3::api_version().version)
              << ",\"firmware\":" << std::quoted(firmware)
              << ",\"protocol\":" << std::quoted(protocol)
              << ",\"joints\":" << layout->joint_count << ",\"requested\":" << samples
              << ",\"successful\":" << times.size() << ",\"errors\":" << failures
              << ",\"elapsed_s\":" << elapsed << ",\"cycles_per_s\":" << times.size() / elapsed;
    std::cout << ",\"writes\":" << writes << ",\"reads\":" << reads
              << ",\"touch_reads\":" << touch_reads << ",\"touch\":" << std::boolalpha << touch
              << ",\"rate_hz\":" << rate << ",\"deadline_misses\":" << misses;
    if (!selection.empty()) {
      std::cout << ",\"touch_module_ids\":[";
      for (std::size_t i = 0; i < selection.size(); ++i) {
        if (i) std::cout << ',';
        std::cout << static_cast<unsigned>(selection[i]);
      }
      std::cout << ']';
    }
    if (control) std::cout << ",\"control\":\"" << (mit ? "mit" : "position")
                           << "\",\"command_timeout_ms\":" << timeout_ms;
    else std::cout << ",\"calls_per_s\":" << times.size() / elapsed;
    std::cout << ",\"io_overruns\":" << overruns
              << ",\"touch_modules\":{";
    bool first_module = true;
    for (const auto &[id, counts] : modules) {
      if (!first_module) std::cout << ',';
      first_module = false;
      std::cout << std::quoted(std::to_string(id)) << ":{";
      bool first_state = true;
      for (const auto &[name, count] : counts) {
        if (!first_state) std::cout << ',';
        first_state = false;
        std::cout << std::quoted(name) << ':' << count;
      }
      std::cout << '}';
    }
    std::cout << '}';
    if (!times.empty()) {
      std::cout << ",\"mean_write_ms\":" << write_ms / times.size()
                << ",\"mean_read_ms\":" << read_ms / times.size()
                << ",\"mean_touch_ms\":" << touch_ms / times.size();
      const auto percentile = [&](int p) { return times[std::ceil(times.size() * p / 100.0) - 1]; };
      std::cout << ",\"mean_ms\":" << std::accumulate(times.begin(), times.end(), 0.0) / times.size()
                << ",\"p95_ms\":" << percentile(95) << ",\"p99_ms\":" << percentile(99);
    }
    std::cout << "}\n";
    return failures ? 1 : 0;
  } catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
