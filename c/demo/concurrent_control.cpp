#include "../common/servo_example.hpp"
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <future>
#include <string>
#include <thread>

int main(int argc, char **argv) try {
  using namespace std::chrono_literals;
  servo_example::Options opts;
  opts.rate = 100;
  if (!servo_example::parse(argc, argv, opts, false, true)) return 0;
  revo3::Manager manager;
  auto hand = manager.connect_auto(opts.device);
  const auto hold = servo_example::checked_positions(hand, opts);
  auto sub = hand.state().subscribe(20ms);
  auto session = hand.motion().open_servo(100ms);
  std::atomic<bool> done{false};
  auto reader = std::async(std::launch::async, [&] {
    while (!done) {
      const auto frame = sub.next();
      std::printf("State %lld.%09lld J0=%.2f deg\n",
                  static_cast<long long>(frame.timestamp.sec),
                  static_cast<long long>(frame.timestamp.nsec),
                  frame.motors.positions_deg[0]);
    }
  });
  try {
    servo_example::schedule(opts, [&](double) {
      if (reader.wait_for(0ms) == std::future_status::ready) return false;
      session.send_position(hold);
      return true;
    });
  } catch (...) {
    done = true;
    throw;
  }
  done = true;
  session.close();
  reader.get();
  return 0;
} catch (const std::exception &error) {
  std::fprintf(stderr, "%s\n", error.what());
  return 1;
}
