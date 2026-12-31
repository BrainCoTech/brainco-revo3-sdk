#include <revo3/revo3.hpp>
#include <iostream>
#include <optional>
#include <string>

int main(int argc, char **argv) try {
  using Mode = revo3::HandControlMode;
  revo3::DiscoveryOptions options;
  std::optional<Mode> mode;
  bool run = false, read = false;
  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    if (arg == "--read") read = true;
    else if (arg == "--run") run = true;
    else if (arg == "--port" && i + 1 < argc) options.port = argv[++i];
    else if (arg == "--mode" && i + 1 < argc) {
      const std::string value = argv[++i];
      if (value == "position") mode = Mode::Position;
      else if (value == "damping") mode = Mode::Damping;
      else if (value == "mit") mode = Mode::Mit;
      else throw std::invalid_argument("Invalid mode");
    } else if (arg == "--help") {
      std::cout << argv[0] << " [--port PORT] --read | --mode position|damping|mit --run\n"
                   "Requires firmware supporting register 900. Changes may affect hand support.\n";
      return 0;
    } else throw std::invalid_argument("Invalid argument: " + arg);
  }
  if (!mode && !read) throw std::invalid_argument("Use --read or --mode with --run");
  if (mode && !run) throw std::invalid_argument("Changing hand support requires --run");
  revo3::Manager manager;
  auto hand = manager.connect_auto(options);
  if (mode) hand.motion().set_control_mode(*mode);
  const auto current = hand.motion().get_control_mode();
  std::cout << "Whole-hand mode: " << static_cast<int>(current)
            << ". Closing does not restore the previous mode.\n";
  if (current != Mode::Mit)
    std::cout << "Explicitly select Mit before trajectory, replay or Servo.\n";
  if (mode && current != *mode) throw std::runtime_error("Mode readback mismatch");
  return 0;
} catch (const std::exception &error) {
  std::cerr << error.what() << ". Inspect state before retrying a write.\n";
  return 1;
}
