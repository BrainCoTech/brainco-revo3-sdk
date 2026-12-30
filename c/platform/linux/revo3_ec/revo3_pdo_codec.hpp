#pragma once

#include "revo3_ethercat.hpp"

#include <algorithm>

namespace revo3::ethercat {

// Each view starts at the first byte of its assigned PDO, not at domain byte 0.
struct PdoInput {
  const std::uint8_t *data;
  std::size_t size;

  std::uint16_t word(std::size_t offset) const {
    return static_cast<std::uint16_t>(data[offset] | (data[offset + 1] << 8));
  }
};

inline bool decode_pdo(const PdoLayout &layout, PdoInput motor, PdoInput touch,
                       MotorFeedback &feedback, TouchPacket &packet) {
  if (!is_valid_pdo_layout(layout) || !motor.data ||
      motor.size < layout.motor_input_process_data_size ||
      (layout.has_touch_pdo &&
       (!touch.data || touch.size < layout.touch_input_process_data_size)))
    return false;

  feedback = {};
  packet = {};
  for (std::size_t i = 0; i < layout.pdo_joint_count; ++i) {
    feedback.status_raw[i] = motor.word(layout.motor_status_offset + i * 2);
    feedback.velocity_raw[i] = motor.word(layout.motor_velocity_offset + i * 2);
    feedback.position_raw[i] = motor.word(layout.motor_position_offset + i * 2);
    feedback.current_raw[i] = motor.word(layout.motor_current_offset + i * 2);
    const auto offset = layout.motor_faults_offset + i * 4;
    feedback.error_raw[i] = motor.word(offset) |
        (static_cast<std::uint32_t>(motor.word(offset + 2)) << 16);
  }
  if (layout.has_touch_pdo) {
    packet.index = touch.word(layout.touch_index_offset);
    packet.length = std::min<std::size_t>(touch.word(layout.touch_length_offset),
                                          layout.touch_packet_capacity);
    for (std::size_t i = 0; i < packet.length; ++i)
      packet.data[i] = touch.word(layout.touch_data_offset + i * 2);
  }
  return true;
}

inline bool encode_pdo(const PdoLayout &layout, const MotorCommand &command,
                       std::uint8_t *output, std::size_t size) {
  if (!is_valid_pdo_layout(layout) || !output ||
      size < layout.output_process_data_size)
    return false;
  auto write = [output](std::size_t offset, std::uint16_t value) {
    output[offset] = static_cast<std::uint8_t>(value);
    output[offset + 1] = static_cast<std::uint8_t>(value >> 8);
  };
  for (std::size_t i = 0; i < layout.pdo_joint_count; ++i) {
    write(layout.output_velocity_offset + i * 2, command.velocity_raw[i]);
    write(layout.output_position_offset + i * 2, command.position_raw[i]);
    write(layout.output_current_offset + i * 2, command.current_raw[i]);
    write(layout.output_kp_offset + i * 2, command.kp_raw[i]);
    write(layout.output_kd_offset + i * 2, command.kd_raw[i]);
  }
  return true;
}

} // namespace revo3::ethercat
