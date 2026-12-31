#pragma once

#include "revo3_ethercat.hpp"

#include <sstream>

namespace revo3::ethercat {

// Read exact-width CoE values in host byte order. Matching only the process
// image size would accept reordered command fields with the same byte count.
template <class Read>
bool detect_mapping(Read read, PdoLayout &layout, std::string &error) {
  error.clear();
  auto check = [&](std::uint16_t index, std::uint8_t sub, unsigned bytes,
                   std::uint32_t low, std::uint32_t high,
                   std::uint32_t &actual) {
    actual = 0;
    const bool ok = read(index, sub, actual, bytes);
    if (ok && actual >= low && actual <= high)
      return true;
    std::ostringstream message;
    message << "PDO mapping 0x" << std::hex << index << ":" << unsigned(sub);
    if (ok) {
      message << " got 0x" << actual << ", expected 0x" << low;
      if (low != high)
        message << "..0x" << high;
    } else {
      message << " read failed (" << bytes << " bytes)";
    }
    error = message.str();
    return false;
  };
  auto expect = [&](std::uint16_t index, std::uint8_t sub, unsigned bytes,
                    std::uint32_t value) {
    std::uint32_t actual;
    return check(index, sub, bytes, value, value, actual);
  };
  auto assignment = [&](std::uint16_t sm, std::uint16_t first,
                        std::uint16_t second, std::uint32_t &count) {
    return check(sm, 0, 1, 1, 2, count) && expect(sm, 1, 2, first) &&
           (count == 1 || expect(sm, 2, 2, second));
  };

  auto detected = default_pdo_layout_value();
  std::uint32_t rx_count, tx_count;
  if (!assignment(kSm2AssignmentIndex, detected.rx_pdo_index,
                  detected.extra_rx_pdo_index, rx_count) ||
      !assignment(kSm3AssignmentIndex, detected.motor_tx_pdo_index,
                  detected.touch_tx_pdo_index, tx_count))
    return false;

  auto array = [&](std::uint16_t pdo, unsigned offset, unsigned count,
                   std::uint32_t object, unsigned bits) {
    for (unsigned i = 1; i <= count; ++i) {
      const auto entry = (object << 16) | (i << 8) | bits;
      if (!expect(pdo, static_cast<std::uint8_t>(offset + i), 4, entry))
        return false;
    }
    return true;
  };
  constexpr unsigned motor_entries = 5 * kPdoJointCount;
  if (!expect(detected.rx_pdo_index, 0, 1, motor_entries) ||
      !expect(detected.motor_tx_pdo_index, 0, 1, motor_entries))
    return false;
  for (unsigned field = 0; field < 5; ++field) {
    const unsigned offset = field * kPdoJointCount;
    if (!array(detected.rx_pdo_index, offset, kPdoJointCount,
               detected.output_object_index + field, 16) ||
        !array(detected.motor_tx_pdo_index, offset, kPdoJointCount,
               detected.motor_input_object_index + field, field == 4 ? 32 : 16))
      return false;
  }

  std::uint32_t extra = 0;
  if (rx_count == 2 &&
      (!check(detected.extra_rx_pdo_index, 0, 1, 1, kPdoJointCount, extra) ||
       !array(detected.extra_rx_pdo_index, 0, extra,
              detected.output_object_index, 16)))
    return false;
  detected.extra_rx_pdo_entry_count = extra;
  detected.output_process_data_size = (motor_entries + extra) * 2;

  const auto touch = detected.touch_tx_pdo_index;
  std::uint32_t entries = 0;
  detected.has_touch_pdo = tx_count == 2;
  if (detected.has_touch_pdo &&
      (!check(touch, 0, 1, 3, 2 + kTouchPacketCapacity, entries) ||
       !expect(touch, 1, 4, 0x70050010) || !expect(touch, 2, 4, 0x70060010) ||
       !array(touch, 2, entries - 2, kTouchSensorDataObjectIndex, 16)))
    return false;
  detected.touch_packet_capacity = detected.has_touch_pdo ? entries - 2 : 0;
  detected.touch_input_process_data_size = entries * 2;
  if (!is_valid_pdo_layout(detected)) {
    error = "Detected PDO layout exceeds codec bounds";
    return false;
  }
  layout = detected;
  return true;
}

} // namespace revo3::ethercat
