#include "../common/servo_example.hpp"
#include <atomic>
#include <csignal>

namespace {
std::atomic<bool> running{true};
}

int main(int argc, char **argv) try {
  servo_example::Options opts;
  if (!servo_example::parse(argc, argv, opts)) return 0;
  std::signal(SIGINT, [](int) { running = false; });
  revo3::Manager manager;
  auto hand = manager.connect_auto(opts.device);
  auto target = servo_example::checked_positions(hand, opts);
  const auto initial = target[opts.joint];
  auto session = hand.motion().open_servo(std::chrono::milliseconds(100));
  servo_example::schedule(opts, [&](double phase) {
    if (!running) return false;
    target[opts.joint] = initial + opts.offset * (1 - std::cos(6.283185307179586 * phase)) / 2;
    session.send_position(target);
    return true;
  });
  if (running && opts.offset != 0) {
    target[opts.joint] = initial;
    session.send_position(target);
  }
  std::printf("Servo session state before close: %d\n", static_cast<int>(session.state()));
  session.close();
  return 0;
} catch (const std::exception &error) {
  std::fprintf(stderr, "%s\n", error.what());
  return 1;
}
