#include "revo3_control.hpp"
#include "revo3_mapping.hpp"
#include "revo3_pdo_codec.hpp"

#include <climits>
#include <cstdlib>
#include <sstream>
#include <soem/soem.h>

namespace revo3::ethercat {
namespace {
constexpr int kFullWkc = 3; // One output and one input FMMU.
bool fail(std::string *error, const std::string &message) {
  if (error)
    *error = message;
  return false;
}
} // namespace

struct Master::Session {
  ecx_contextt context{};
  // SOEM accepts no capacity argument. Reserve both uint16 bit counts
  // rounded up to bytes, plus the optional mailbox status byte.
  std::array<std::uint8_t, 2 * 8192 + 1> image{};
  bool opened = false;
  bool mapped = false;
  bool dc = false;
  bool activation_attempted = false;
  bool operational = false;
  BusState last_bus{};
  std::uint64_t last_received_ns = 0;

  bool request(std::uint16_t state) {
    context.slavelist[1].state = state;
    return ecx_writestate(&context, 1) > 0;
  }

  bool check(std::uint16_t state, int timeout = 0) {
    return ecx_statecheck(&context, 1, state, timeout) == state &&
           context.slavelist[1].state == state;
  }

  std::string status() const {
    const auto &slave = context.slavelist[1];
    std::ostringstream out;
    out << " (AL state=0x" << std::hex << slave.state
        << ", status=0x" << slave.ALstatuscode << ')';
    return out.str();
  }

  int transfer() {
    if (ecx_send_processdata(&context) <= 0)
      return EC_NOFRAME;
    return ecx_receive_processdata(&context, EC_TIMEOUTRET);
  }

  void drain_errors(std::uint32_t *abort_code) {
    ec_errort entry{};
    while (ecx_poperror(&context, &entry))
      if (abort_code && entry.Etype == EC_ERR_TYPE_SDO_ERROR)
        *abort_code = entry.AbortCode;
  }

  ~Session() {
    if (!opened)
      return;
    if (mapped) {
      std::fill_n(image.begin(), context.grouplist[0].Obytes, 0);
      transfer();
      if (request(EC_STATE_PRE_OP))
        check(EC_STATE_PRE_OP, EC_TIMEOUTSTATE);
    }
    if (dc)
      ecx_dcsync0(&context, 1, FALSE, 0, 0);
    ecx_close(&context);
  }
};

Master::Master(std::uint16_t position, unsigned index, const PdoLayout &layout)
    : slave_position_(position), master_index_(index), layout_(layout),
      touch_requested_(layout.has_touch_pdo) {}

Master::~Master() { shutdown(); }

void Master::shutdown() {
  session_.reset();
  active_ = outputs_initialized_ = false;
  command_ = {};
  feedback_ = {};
  touch_packet_ = {};
}

bool Master::initialize_sdo(std::string *error) {
  if (session_)
    return fail(error, "Close the previous SOEM session first");
  const char *iface = std::getenv("REVO3_SOEM_IFACE");
  if (!iface || !*iface || slave_position_ || master_index_)
    return fail(error, "Set REVO3_SOEM_IFACE and use master 0, slave position 0");
  auto s = std::make_unique<Session>();
  auto &ctx = s->context;
  if (ecx_init(&ctx, iface) <= 0)
    return fail(error, std::string("Cannot open SOEM interface ") + iface);
  s->opened = true;
  if (ecx_config_init(&ctx) != 1 || ctx.slavecount != 1)
    return fail(error, "Expected one dedicated Revo3 slave, found " +
                       std::to_string(ctx.slavecount));
  const auto &slave = ctx.slavelist[1];
  if (slave.eep_man != kVendorId || slave.eep_id != kProductCode)
    return fail(error, "Unexpected EtherCAT vendor or product code");
  if (!s->check(EC_STATE_PRE_OP, EC_TIMEOUTSTATE))
    return fail(error, "Cannot reach PRE-OP" + s->status());
  session_ = std::move(s);
  return true;
}

bool Master::read_sdo(std::uint16_t index, std::uint8_t sub, void *data,
                      std::size_t capacity, std::size_t *result,
                      std::uint32_t *abort_code) {
  if (abort_code)
    *abort_code = 0;
  if (result)
    *result = 0;
  if (!session_ || session_->mapped || !data || !capacity || capacity > INT_MAX)
    return false;
  int size = static_cast<int>(capacity);
  session_->drain_errors(nullptr);
  if (ecx_SDOread(&session_->context, 1, index, sub, FALSE, &size, data,
                  EC_TIMEOUTRXM) <= 0 || size <= 0 ||
      static_cast<std::size_t>(size) > capacity) {
    session_->drain_errors(abort_code);
    return false;
  }
  if (result)
    *result = size;
  return true;
}

bool Master::write_sdo(std::uint16_t index, std::uint8_t sub, const void *data,
                       std::size_t size, std::uint32_t *abort_code) {
  if (abort_code)
    *abort_code = 0;
  if (!session_ || session_->mapped || !data || !size || size > INT_MAX)
    return false;
  session_->drain_errors(nullptr);
  if (ecx_SDOwrite(&session_->context, 1, index, sub, FALSE,
                   static_cast<int>(size), data, EC_TIMEOUTRXM) > 0)
    return true;
  session_->drain_errors(abort_code);
  return false;
}

bool Master::initialize(std::string *error) {
  if (!session_ && !initialize_sdo(error))
    return false;
  auto &s = *session_;
  if (s.mapped)
    return fail(error, "Reopen SOEM before mapping a new process image");
  auto read = [&](std::uint16_t index, std::uint8_t sub, std::uint32_t &value,
                  unsigned bytes) {
    std::uint8_t data[4]{};
    std::size_t size = 0;
    if (bytes > sizeof(data) || !read_sdo(index, sub, data, sizeof(data), &size)
        || size != bytes)
      return false;
    value = 0;
    for (unsigned i = 0; i < bytes; ++i)
      value |= static_cast<std::uint32_t>(data[i]) << (8 * i);
    return true;
  };
  std::string reason;
  if (!detect_mapping(read, layout_, reason))
    return fail(error, reason);

  auto &ctx = s.context;
  ctx.manualstatechange = 1;
  const int length = ecx_config_map_group(&ctx, s.image.data(), 0);
  const auto &group = ctx.grouplist[0];
  const auto &slave = ctx.slavelist[1];
  const auto rx = layout_.output_process_data_size;
  const auto tx = layout_.motor_input_process_data_size +
                  layout_.touch_input_process_data_size;
  if (length <= 0 || static_cast<std::size_t>(length) < rx + tx ||
      static_cast<std::size_t>(length) > s.image.size() ||
      group.Obytes != rx || group.Ibytes != tx ||
      group.outputsWKC != 1 || group.inputsWKC != 1 ||
      slave.Obytes != rx || slave.Ibytes != tx ||
      slave.Obits != rx * 8 || slave.Ibits != tx * 8 ||
      slave.Ostartbit || slave.Istartbit || slave.outputs != s.image.data() ||
      slave.inputs != s.image.data() + rx) {
    shutdown();
    return fail(error, "SOEM process image differs from Revo3 CoE mapping");
  }
  s.mapped = true;
  layout_.has_touch_pdo &= touch_requested_;
  return true;
}

bool Master::activate(std::string *error) {
  if (!session_ || !session_->mapped || session_->activation_attempted)
    return fail(error, "Expected a mapped PRE-OP session");
  auto &s = *session_;
  s.activation_attempted = true;
  if (dc_config_.enabled) {
    if (dc_config_.assign_activate != kDefaultDcAssignActivate ||
        !dc_config_.sync0_cycle_ns || dc_config_.sync1_cycle_ns ||
        dc_config_.sync1_shift_ns || !ecx_configdc(&s.context))
      return fail(error, "SOEM requires a DC slave and SYNC0 only (0x0300)");
    ecx_dcsync0(&s.context, 1, TRUE, dc_config_.sync0_cycle_ns,
                dc_config_.sync0_shift_ns);
    s.dc = true;
  }
  if (!s.request(EC_STATE_SAFE_OP) || !s.check(EC_STATE_SAFE_OP, EC_TIMEOUTSTATE))
    return fail(error, "Cannot reach SAFE-OP" + s.status());
  active_ = true;
  return true;
}

bool Master::wait_for_operational(unsigned timeout_ms, std::uint64_t period,
                                  std::string *error) {
  if (!active_ || session_->operational || !cycle())
    return fail(error, "Expected valid idle SAFE-OP feedback before OP");
  auto &s = *session_;
  command_.position_raw = feedback_.position_raw;
  if (!s.request(EC_STATE_OPERATIONAL))
    return fail(error, "Cannot request OP");
  auto next = monotonic_time_ns();
  const auto deadline = next + static_cast<std::uint64_t>(timeout_ms) * 1000000;
  do {
    const int wkc = s.transfer();
    if (s.check(EC_STATE_OPERATIONAL) && wkc == kFullWkc) {
      s.operational = true;
      if (cycle())
        return true;
      break;
    }
    if (s.context.slavelist[1].state & EC_STATE_ERROR)
      break;
    next += period ? period : 1000000;
    sleep_until_monotonic_ns(std::min(next, deadline));
  } while (monotonic_time_ns() < deadline);
  active_ = false;
  return fail(error, "Failed to reach OP with WKC=3" + s.status());
}

bool Master::cycle(std::uint64_t now) { return exchange(now, nullptr, 0); }

bool Master::controlled_cycle(PdoControl &control, std::uint64_t now,
                              std::uint64_t period) {
  if (active_ && session_->operational && exchange(now, &control, period))
    return true;
  auto bus = session_ ? session_->last_bus : BusState{};
  bus.complete = false;
  command_ = control.step(bus, {}, {}, monotonic_time_ns(), period);
  return false;
}

bool Master::exchange(std::uint64_t, PdoControl *control, std::uint64_t period) {
  if (!active_)
    return false;
  auto &s = *session_;
  const auto &slave = s.context.slavelist[1];
  if (!s.operational)
    command_ = {};
  else if (control)
    // SOEM sends before receiving. Use the last verified input sample.
    command_ = control->step(s.last_bus, feedback_, touch_packet_,
                             monotonic_time_ns(), period, s.last_received_ns);
  if (!encode_pdo(layout_, command_, slave.outputs, slave.Obytes))
    return false;
  const int wkc = s.transfer();
  const auto received_ns = monotonic_time_ns();
  const auto state = s.operational ? EC_STATE_OPERATIONAL : EC_STATE_SAFE_OP;
  const bool state_ok = s.check(state);
  s.last_bus = {static_cast<unsigned>(std::max(0, wkc)), wkc == kFullWkc,
                s.operational && state_ok};
  if ((wkc != kFullWkc && (s.operational || wkc != 1)) || !state_ok ||
      !decode_pdo(layout_, {slave.inputs, layout_.motor_input_process_data_size},
                  {slave.inputs + layout_.motor_input_process_data_size,
                   layout_.touch_input_process_data_size}, feedback_, touch_packet_)) {
    active_ = outputs_initialized_ = false;
    command_ = {};
    std::fill_n(slave.outputs, slave.Obytes, 0);
    s.transfer();
    return false;
  }
  s.last_received_ns = received_ns;
  outputs_initialized_ = s.operational;
  return true;
}
} // namespace revo3::ethercat
