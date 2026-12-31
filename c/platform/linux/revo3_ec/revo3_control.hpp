#pragma once

#include "revo3_ethercat.hpp"

#include <algorithm>
#include <atomic>
#include <mutex>
#include <string_view>

namespace revo3::ethercat {

// One controller per hand. All times use the same monotonic nanosecond clock.
struct BusState {
  unsigned int wkc = 0;
  bool complete = false;
  bool operational = false;
  bool valid() const { return operational && complete && wkc != 0; }
};

struct ControlSnapshot {
  BusState bus{};
  MotorFeedback feedback{};
  TouchPacket touch{};
  std::array<char, 32> source{};
  std::uint64_t owner = 0;
  std::uint64_t timestamp_ns = 0; // Host receive time of the feedback sample.
  std::uint64_t max_jitter_ns = 0;
  std::uint64_t cycles = 0;
  std::uint64_t invalid_cycles = 0;
  std::uint64_t timeouts = 0;
  std::uint64_t submitted = 0;
  std::uint64_t replaced = 0;
  bool active = false;
};

class PdoControl {
  using Id = std::uint64_t;
  static constexpr Id offline = std::numeric_limits<Id>::max();
  static_assert(std::atomic<Id>::is_always_lock_free);

  struct Target {
    Id id = 0;
    std::array<char, 32> name{};
    MotorCommand command{};
    std::uint64_t updated = 0;
    std::uint64_t timeout = 0;
    std::uint64_t submitted = 0;
    std::uint64_t replaced = 0;
    bool expired(std::uint64_t now) const {
      return now >= updated && now - updated >= timeout;
    }
  };

public:
  // Producer calls are serialized. Zero means unavailable or invalid.
  Id acquire(std::string_view name, std::uint64_t now, std::uint64_t timeout_ns) {
    if (!timeout_ns || name.empty() || name.size() > 31 ||
        name.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-")
            != std::string_view::npos)
      return 0;
    std::lock_guard<std::mutex> lock(input_);
    Id expected = 0;
    if (next_ == offline || !owner_.compare_exchange_strong(expected, next_))
      return 0;
    pending_ = {};
    pending_.id = next_++;
    std::copy(name.begin(), name.end(), pending_.name.begin());
    pending_.updated = now;
    pending_.timeout = timeout_ns;
    unread_ = false;
    return pending_.id;
  }

  bool submit(Id id, const MotorCommand &command, std::uint64_t now) {
    std::lock_guard<std::mutex> lock(input_);
    if (!id || id != pending_.id || id != owner_.load() ||
        now < pending_.updated || pending_.expired(now))
      return false;
    pending_.command = command;
    pending_.updated = now;
    ++pending_.submitted;
    if (unread_)
      ++pending_.replaced;
    unread_ = true;
    return true;
  }

  bool release(Id id) {
    return id && id != offline && owner_.compare_exchange_strong(id, 0);
  }

  // Only the cycle thread can read this view. Other threads use snapshot().
  const ControlSnapshot &cycle_state() const { return state_; }

  ControlSnapshot snapshot() const {
    std::lock_guard<std::mutex> lock(output_);
    return published_;
  }

  // Only the PDO thread calls step(). Never wait for producers or readers.
  MotorCommand step(BusState bus, const MotorFeedback &feedback,
                    const TouchPacket &touch, std::uint64_t now,
                    std::uint64_t period_ns) {
    return step(bus, feedback, touch, now, period_ns, now);
  }

  // Send-first masters use an earlier sample, but deadlines use this cycle.
  MotorCommand step(BusState bus, const MotorFeedback &feedback,
                    const TouchPacket &touch, std::uint64_t now,
                    std::uint64_t period_ns, std::uint64_t received_ns) {
    if (state_.cycles) {
      const auto dt = now - last_cycle_ns_;
      const auto jitter = dt > period_ns ? dt - period_ns : period_ns - dt;
      state_.max_jitter_ns = std::max(state_.max_jitter_ns, jitter);
    }
    ++state_.cycles;
    last_cycle_ns_ = now;
    state_.bus = bus;
    if (!bus.valid()) {
      owner_.store(offline);
      ++state_.invalid_cycles;
    } else {
      Id expected = offline;
      owner_.compare_exchange_strong(expected, 0);
      state_.feedback = feedback;
      state_.touch = touch;
      state_.timestamp_ns = received_ns;
      std::unique_lock<std::mutex> lock(input_, std::try_to_lock);
      if (lock) {
        current_ = pending_;
        unread_ = false;
      }
      if (current_.id && current_.expired(now) && release(current_.id))
        ++state_.timeouts;
    }

    const Id owner = owner_.load();
    const bool owned = current_.id && current_.id == owner;
    state_.owner = owned ? owner : 0;
    state_.source = owned ? current_.name : std::array<char, 32>{};
    state_.submitted = owned ? current_.submitted : 0;
    state_.replaced = owned ? current_.replaced : 0;
    state_.active = owned && current_.submitted != 0;
    std::unique_lock<std::mutex> lock(output_, std::try_to_lock);
    if (lock)
      published_ = state_;

    // Clear gains and feedforward. Never replay an old source after recovery.
    MotorCommand idle{};
    idle.position_raw = state_.feedback.position_raw;
    return state_.active ? current_.command : idle;
  }

private:
  std::atomic<Id> owner_{offline};
  std::mutex input_;
  Id next_ = 1;
  Target pending_{};
  bool unread_ = false;
  Target current_{};
  std::uint64_t last_cycle_ns_ = 0;
  ControlSnapshot state_{};
  mutable std::mutex output_;
  ControlSnapshot published_{};
};

} // namespace revo3::ethercat
