"""Shared helpers for Revo 3 examples."""

import math


def enum_name(value) -> str:
    """Return the variant name for a PyO3 or Python enum."""
    name = getattr(value, "name", None)
    return str(name) if name else str(value).rsplit(".", 1)[-1]


def timestamp_record(timestamp, *, clock_name_only=False) -> dict:
    """Preserve the clock format of the target recording."""
    clock = enum_name(timestamp.clock) if clock_name_only else str(timestamp.clock)
    return {"clock": clock, "sec": timestamp.sec, "nsec": timestamp.nsec}


def validate_count_interval(parser, count, interval):
    if count < 1 or not math.isfinite(interval) or interval < 0:
        parser.error("Use a positive count and nonnegative finite interval")


def int_to_baudrate(value: int, baud_cls):
    """Convert a bit rate using the caller's SDK enum."""
    rates = {1000000: baud_cls.Baud1Mbps, 2000000: baud_cls.Baud2Mbps,
             3000000: baud_cls.Baud3Mbps, 5000000: baud_cls.Baud5Mbps}
    if value not in rates:
        raise ValueError(f"Invalid RS485 baudrate: {value} bps. Supported values: {list(rates)}")
    return rates[value]


def describe_error(error: Exception) -> str:
    fields = [f"type={type(error).__name__}", f"message={error}"]
    for name in (
        "category",
        "code",
        "operation_effect",
        "recovery_requirement",
        "retryable",
        "low_level_cause",
    ):
        value = getattr(error, name, None)
        if value is not None:
            fields.append(f"{name}={value}")
    return " ".join(fields)
