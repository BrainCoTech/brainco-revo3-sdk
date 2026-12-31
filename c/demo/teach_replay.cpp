#include <revo3/revo3.hpp>
#include "../common/teaching_mode_check.hpp"
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <set>
#include <sstream>

namespace {
using Millis = std::chrono::milliseconds;
struct Recording {
  std::string product, side, layout;
  int count = 0, joint = -1, period = 10;
  std::vector<std::vector<float>> rows;
};

void require(bool condition, const std::string &message) {
  if (!condition) throw std::runtime_error(message);
}

bool identifier(const std::string &s) {
  return !s.empty() && s.find_first_not_of(
      "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-") == std::string::npos;
}

void check(const Recording &r) {
  require(identifier(r.product) && identifier(r.layout) && (r.side == "Left" || r.side == "Right"),
          "Invalid identity");
  require((r.count == 13 || r.count == 16 || r.count == 21) &&
          r.joint >= -1 && r.joint < r.count && r.period > 0, "Invalid joint or period");
  for (const auto &row : r.rows) {
    require(row.size() == static_cast<size_t>(r.joint < 0 ? r.count : 1), "Wrong frame width");
    for (float v : row) require(std::isfinite(v), "Nonfinite position");
  }
}

// Strict subset of JSON for the fixed ASCII recording schema.
Recording load(const std::string &path) {
  std::ifstream in(path);
  require(in.good(), "Cannot open trajectory");
  auto expect = [&](char c) { require((in >> std::ws).get() == c, "Invalid JSON"); };
  auto take = [&](char c) {
    if ((in >> std::ws).peek() != c) return false;
    in.get();
    return true;
  };
  auto token = [&] {
    expect('"');
    std::string s;
    require(static_cast<bool>(std::getline(in, s, '"')) && identifier(s), "Invalid string");
    return s;
  };
  auto number = [&](bool integer) {
    in >> std::ws;
    std::string s;
    auto digits = [&] {
      require(std::isdigit(in.peek()), "Expected digit");
      while (std::isdigit(in.peek())) s += static_cast<char>(in.get());
    };
    if (in.peek() == '-') s += static_cast<char>(in.get());
    if (in.peek() == '0') s += static_cast<char>(in.get());
    else digits();
    if (!integer && in.peek() == '.') {
      s += static_cast<char>(in.get());
      digits();
    }
    if (!integer && (in.peek() == 'e' || in.peek() == 'E')) {
      s += static_cast<char>(in.get());
      if (in.peek() == '-' || in.peek() == '+') s += static_cast<char>(in.get());
      digits();
    }
    return s;
  };
  Recording r;
  std::set<std::string> keys;
  expect('{');
  do {
    const auto k = token();
    require(keys.insert(k).second, "Duplicate key");
    expect(':');
    if (k == "schema") require(token() == "revo3.teach.v1", "Wrong schema");
    else if (k == "product_code") r.product = token();
    else if (k == "hand_side") r.side = token();
    else if (k == "layout_id") r.layout = token();
    else if (k == "unit") require(token() == "deg", "Wrong unit");
    else if (k == "joint_count") r.count = std::stoi(number(true));
    else if (k == "joint") r.joint = std::stoi(number(true));
    else if (k == "period_ms") r.period = std::stoi(number(true));
    else if (k == "positions") {
      expect('[');
      do {
        expect('[');
        auto &row = r.rows.emplace_back();
        do { row.push_back(static_cast<float>(std::stod(number(false)))); } while (take(','));
        expect(']');
      } while (take(','));
      expect(']');
    } else throw std::runtime_error("Unknown field " + k);
  } while (take(','));
  expect('}');
  require(keys.size() == 9 && (in >> std::ws).eof(), "Incomplete or trailing JSON");
  check(r);
  return r;
}

void save(const Recording &r, const std::string &path) {
  check(r);
  require(!r.rows.empty(), "Empty recording");
  std::ostringstream out;
  out << std::setprecision(9) << R"({"schema":"revo3.teach.v1","unit":"deg","product_code":)"
      << std::quoted(r.product) << R"(,"hand_side":)" << std::quoted(r.side)
      << R"(,"layout_id":)" << std::quoted(r.layout) << R"(,"joint_count":)" << r.count
      << R"(,"joint":)" << r.joint << R"(,"period_ms":)" << r.period << R"(,"positions":[)";
  for (size_t i = 0; i < r.rows.size(); ++i) {
    out << (i ? ",[" : "[");
    for (size_t j = 0; j < r.rows[i].size(); ++j) out << (j ? "," : "") << r.rows[i][j];
    out << ']';
  }
  out << "]}";
  const auto text = out.str();
  auto *file = std::fopen(path.c_str(), "wbx");
  require(file, "Cannot create new recording");
  const auto written = std::fwrite(text.data(), 1, text.size(), file);
  require(std::fclose(file) == 0 && written == text.size(), "Cannot write recording");
}
}  // namespace

int main(int argc, char **argv) try {
  revo3::DiscoveryOptions options;
  std::string action, path;
  bool run = false;
  int repeat = 1, joint = -1;
  double frequency = 100, duration = 5, tolerance = 2;
  float kp = 1, kd = 0.1f;
  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    auto value = [&]() -> std::string {
      require(++i < argc, "Missing option value");
      return argv[i];
    };
    auto numeric = [&] {
      auto s = value();
      size_t end;
      auto n = std::stod(s, &end);
      require(end == s.size() && std::isfinite(n) && n >= 0, "Invalid " + arg);
      return n;
    };
    auto integer = [&] {
      auto s = value();
      size_t end;
      auto n = std::stoi(s, &end, arg == "--slave-id" ? 0 : 10);
      require(end == s.size() && n >= 0, "Invalid " + arg);
      return n;
    };
    if (arg == "-h" || arg == "--help") {
      std::cout << "teach_replay [--port PORT] [--slave-id ID] ACTION FILE\n"
                   "record FILE [--duration 5] [--frequency 100] [--joint J] --run\n"
                   "replay FILE [--repeat 1] [--kp 1] [--kd 0.1] [--start-tolerance-deg 2] --run\n"
                   "validate FILE (offline). Check workspace and stop path before --run.\n";
      return 0;
    } else if (arg == "--port") options.port = value();
    else if (arg == "--slave-id") {
      int id = integer();
      require(id > 0 && id <= 255, "Invalid slave ID");
      options.slave_id = id;
    } else if (action.empty() && (arg == "record" || arg == "replay" || arg == "validate")) {
      action = arg;
      path = value();
    } else if (arg == "--run") run = true;
    else if (action == "record" && arg == "--joint") joint = integer();
    else if (action == "record" && arg == "--duration") duration = numeric();
    else if (action == "record" && arg == "--frequency") frequency = numeric();
    else if (action == "replay" && arg == "--repeat") repeat = integer();
    else if (action == "replay" && arg == "--kp") kp = numeric();
    else if (action == "replay" && arg == "--kd") kd = numeric();
    else if (action == "replay" && arg == "--start-tolerance-deg") tolerance = numeric();
    else throw std::invalid_argument("Unexpected argument " + arg);
  }
  require(!path.empty(), "Use --help for usage");
  if (action == "validate") {
    const auto r = load(path);
    std::cout << "Validated " << r.rows.size() << " frames offline\n";
    return 0;
  }
  require(run && repeat > 0 && std::isfinite(kp) && std::isfinite(kd), "Require --run and valid parameters");
  const bool record = action == "record";
  auto r = record ? Recording{} : load(path);
  const auto period = std::round(1000 / frequency), ms = std::round(duration * 1000);
  require(frequency > 0 && period >= 1 && period <= ms && ms <= 2147483647, "Invalid timing");
  if (record) require(!std::ifstream(path), "Use a new file");
  revo3::Manager manager;
  auto hand = manager.connect_auto(options);
  const auto info = hand.device_info();
  const auto layout = hand.joint_layout();
  require(layout.has_value(), "Missing layout");
  const std::string side = info.hand_side == revo3::HandSide::Left ? "Left" :
                           info.hand_side == revo3::HandSide::Right ? "Right" : "Unknown";
  if (record) {
    r = {info.product_code, side, layout->layout_id, layout->joint_count, joint, static_cast<int>(period), {}};
    check(r);
    std::cout << "Recording at " << period << " ms. Guide the hand manually." << std::endl;
    const Millis length(static_cast<int>(ms)), dt(r.period);
    if (joint < 0) r.rows = hand.motion().teach_hand(length, dt);
    else for (float x : hand.motion().teach_joint(joint, length, dt)) r.rows.push_back({x});
    save(r, path);
    std::cout << "Saved " << r.rows.size() << " frames\n";
    return 0;
  }
  require(info.product_code == r.product && side == r.side && layout->layout_id == r.layout &&
          layout->joint_count == r.count, "Device, hand side or layout mismatch");
  std::vector<float> single;
  if (r.joint >= 0) for (const auto &row : r.rows) single.push_back(row[0]);
  for (int n = 0; n < repeat; ++n) {
    const auto config = hand.config().snapshot();
    const auto health = hand.health().snapshot();
    require(!config.software_stop_enabled && !revo3_example::teaching_mode_blocks_motion(config) && !health.system_error_code &&
            !health.system_state && !health.faulted_motor_count && health.safety_state < 2,
            "Check health, teaching mode and software stop before replay");
    for (const auto &row : r.rows) {
      for (size_t col = 0; col < row.size(); ++col) {
        const auto j = r.joint < 0 ? col : static_cast<size_t>(r.joint);
        const auto lo = config.joint_min_position_deg[j], hi = config.joint_max_position_deg[j];
        require(std::isfinite(lo) && std::isfinite(hi) && lo <= row[col] && row[col] <= hi,
                "Trajectory exceeds limits at J" + std::to_string(j));
      }
    }
    const auto state = hand.state().snapshot();
    for (size_t col = 0; col < r.rows.front().size(); ++col) {
      const auto j = r.joint < 0 ? col : static_cast<size_t>(r.joint);
      require(std::abs(state.motors.positions_deg[j] - r.rows.front()[col]) <= tolerance,
              "Check start posture at J" + std::to_string(j));
    }
    if (r.joint < 0) hand.motion().replay_hand(r.rows, Millis(r.period), kp, kd);
    else hand.motion().replay_joint(r.joint, single, Millis(r.period), kp, kd);
  }
  return 0;
} catch (const std::exception &error) {
  std::cerr << error.what() << '\n';
  return 1;
}
