#include "revo3_ethercat.hpp"

#include <iostream>

int main() {
  using namespace revo3::ethercat;
  Master master;
  std::string error;
  if (!master.initialize(&error) || !master.activate(&error)) {
    std::cerr << error << '\n';
    return 1;
  }
  const auto &layout = master.pdo_layout();
  std::cout << "SAFE-OP Rx bytes=" << layout.output_process_data_size
            << " motor Tx bytes=" << layout.motor_input_process_data_size
            << " touch words=" << layout.touch_packet_capacity << '\n';
  auto next = monotonic_time_ns();
  for (int i = 0; i < 200; ++i) {
    if (!master.cycle()) {
      std::cerr << "Invalid SAFE-OP state, WKC or PDO data\n";
      return 1;
    }
    if (i % 20 == 0)
      std::cout << "J0 position_raw=" << master.feedback().position_raw[0]
                << " touch_index=" << master.touch_packet().index
                << " touch_length=" << master.touch_packet().length << '\n';
    next += 5000000;
    sleep_until_monotonic_ns(next);
  }
}
