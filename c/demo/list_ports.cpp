#include <revo3/revo3.hpp>

#include <iostream>

int main() {
  try {
    // Replace the sample IDs with your adapter's VID/PID. Keep SDK defaults.
    revo3::configure_usb_vid_pid_allowlist({{0x1234, 0x5678}}, true);
    const auto ports = revo3::list_available_ports();
    std::cout << "Candidate serial ports: " << ports.size() << '\n';
    for (const auto &port : ports) {
      std::cout << port.port_name;
      if (port.vid && port.pid) {
        std::cout << std::hex << " VID=0x" << *port.vid << " PID=0x" << *port.pid
                  << std::dec;
      }
      if (port.serial_number) std::cout << " SN=" << *port.serial_number;
      if (port.manufacturer) std::cout << " Manufacturer=" << *port.manufacturer;
      if (port.product_name) std::cout << " Product=" << *port.product_name;
      std::cout << '\n';
    }

    revo3::Manager manager;
    std::cout << "Manager ports count: " << manager.list_ports().size() << '\n';
    manager.close();
  } catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
