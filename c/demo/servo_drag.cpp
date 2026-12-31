#include "../common/servo_example.hpp"

int main(int argc, char **argv) try {
  servo_example::Options opts;
  if (!servo_example::parse(argc, argv, opts, true)) return 0;
  revo3::Manager manager;
  auto hand = manager.connect_auto(opts.device);
  const auto initial =
      servo_example::checked_positions(hand, opts, servo_example::PositionScope::Joint)[opts.joint];
  auto motion = hand.motion();
  motion.start_servo_drag(opts.joint, initial);
  try {
    servo_example::schedule(opts, [&](double phase) {
      const auto target = initial + opts.offset * (1 - std::cos(6.283185307179586 * phase)) / 2;
      motion.update_servo_drag(opts.joint, target);
      return true;
    });
  } catch (...) {
    try { motion.cancel_servo_drag(opts.joint); } catch (...) {}
    throw;
  }
  if (opts.cancel) motion.cancel_servo_drag(opts.joint);
  else motion.stop_servo_drag(opts.joint, initial);
  return 0;
} catch (const std::exception &error) {
  std::fprintf(stderr, "%s\n", error.what());
  return 1;
}
