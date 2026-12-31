#include <revo3/revo3.hpp>
#include <iostream>
#include <map>
#include <string>

int main(int argc, char **argv) try {
  using Rate = revo3::Rs485Baudrate;
  const std::map<std::string, Rate> rates{
      {"1000000", Rate::Baud1Mbps}, {"2000000", Rate::Baud2Mbps},
      {"3000000", Rate::Baud3Mbps}, {"5000000", Rate::Baud5Mbps}};
  revo3::DiscoveryOptions options;
  options.protocol = revo3::ProtocolType::Modbus;
  options.slave_id = 1;
  options.broadcast = false;
  std::string current, target;
  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    if (arg == "--help") {
      std::cout << "rs485_baudrate --port PORT [--slave-id ID] --current-baudrate BPS "
                   "--target-baudrate BPS\nWrites and verifies 1000000, 2000000, 3000000 or 5000000 bps.\n";
      return 0;
    }
    if (++i == argc) throw std::invalid_argument("Missing value for " + arg);
    const std::string value = argv[i];
    if (arg == "--port") options.port = value;
    else if (arg == "--current-baudrate") current = value;
    else if (arg == "--target-baudrate") target = value;
    else if (arg == "--slave-id") {
      std::size_t end;
      const int id = std::stoi(value, &end);
      if (end != value.size() || id < 1 || id > 247)
        throw std::invalid_argument("Expected Modbus slave ID 1..247");
      options.slave_id = static_cast<std::uint8_t>(id);
    } else throw std::invalid_argument("Unknown option " + arg);
  }
  if (options.port.empty() || !rates.count(current) || !rates.count(target))
    throw std::invalid_argument("Specify a port and both supported rates (see --help)");
  options.modbus_baudrate = std::stoul(current);
  {
    revo3::Manager manager;
    auto hand = manager.connect_auto(options);
    try {
      hand.config().set_rs485_baudrate(rates.at(target));
    } catch (const revo3::SdkError &error) {
      if (error.code() != revo3::SdkErrorCode::Timeout) throw;
      std::cerr << "Write timed out. Reconnecting without retrying the write.\n";
    }
  }
  options.modbus_baudrate = std::stoul(target);
  revo3::Manager manager;
  auto hand = manager.connect_auto(options);
  if (hand.config().snapshot().rs485_baudrate != options.modbus_baudrate)
    throw std::runtime_error("Baud rate readback mismatch");
  std::cout << "Verified " << target << " bps\n";
  return 0;
} catch (const std::exception &error) {
  std::cerr << error.what() << '\n';
  return 1;
}
