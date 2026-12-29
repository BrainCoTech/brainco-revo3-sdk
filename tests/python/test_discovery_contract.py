"""Check discovery conversions and resource ownership without opening any device."""
import asyncio
import contextlib
import io
import logging
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "python" if (ROOT / "examples" / "python").exists() else ROOT / "python"
sys.path.insert(0, str(EXAMPLES / "revo3"))
# Restore only the logger stub. Removing native modules from sys.modules
# would cause the SDK to register its logger twice on the next import.
_previous_logger = sys.modules.get("logger")
try:
    sys.modules["logger"] = SimpleNamespace(getLogger=lambda level: logging.getLogger("test"))
    import discover_devices as discovery
    import common_imports as common
finally:
    if _previous_logger is None:
        sys.modules.pop("logger", None)
    else:
        sys.modules["logger"] = _previous_logger


class DiscoveryContract(unittest.IsolatedAsyncioTestCase):
    def test_only_documented_bps_values_are_converted(self):
        class Rates:
            Baud1Mbps, Baud2Mbps, Baud3Mbps, Baud5Mbps = range(1, 5)

            def __new__(cls, ordinal):
                return ordinal

        with patch.object(common, "sdk", SimpleNamespace(Rs485Baudrate=Rates)):
            for bps, rate in [(1_000_000, 1), (2_000_000, 2), (3_000_000, 3), (5_000_000, 4)]:
                self.assertEqual(common.int_to_baudrate(bps), rate)
            for value in [1, 2, 3, 12345]:
                with self.subTest(value=value), self.assertRaises(ValueError):
                    common.int_to_baudrate(value)

    def test_released_enum_display_keeps_product_details(self):
        class Model:
            int_value = 27

            def __str__(self):
                return "Revo3Model.BasicTouch"

        with patch.object(common, "sdk", object()):
            self.assertEqual(common.get_model_name(Model()), "Revo3 Basic Touch (13 DoF)")
            self.assertEqual(common.get_model_name(27), "Revo3 Basic Touch (13 DoF)")
            self.assertEqual(common.get_model_name(99), "99")

    def test_canfd_accepts_supported_units_only(self):
        options = SimpleNamespace(Baud1Mbps=1, Baud2Mbps=2, Baud4Mbps=4, Baud5Mbps=5)
        with patch.object(discovery, "sdk", SimpleNamespace(CanFdBaudrate=options)):
            for rate in [1, 2, 4, 5]:
                for value in [rate, f"{rate}M", f"{rate}Mbps", rate * 1_000_000,
                              f"{rate * 1_000_000}bps"]:
                    self.assertEqual(discovery.parse_canfd_data_baudrate(value), rate)
            for value in ["5ps", "5spam", "1MbpsMbps", "3M"]:
                with self.assertRaises(ValueError):
                    discovery.parse_canfd_data_baudrate(value)

    async def check_failure(self, phase, error):
        hand = SimpleNamespace(
            device_info=None, firmware_info=SimpleNamespace(controller_firmware_version="test"),
            touch=SimpleNamespace(layout=None), close=AsyncMock())
        device = SimpleNamespace(model=None, protocol_type=None, hand_side=None, port_name="test",
                                 slave_id=1, nominal_baudrate_bps=1_000_000,
                                 serial_number=None, firmware_version=None)
        manager = SimpleNamespace(discover=AsyncMock(return_value=[device]),
                                  connect=AsyncMock(return_value=hand), close=AsyncMock())
        if phase == "discover":
            manager.discover.side_effect = error
        elif phase == "connect":
            manager.connect.side_effect = error
        elif phase == "close":
            hand.close.side_effect = error
        fake = SimpleNamespace(Manager=lambda: manager, LogLevel=SimpleNamespace(Warn=0),
                               ProtocolType=SimpleNamespace(Auto=0, CanFd=1))
        with patch.object(discovery, "sdk", fake), patch.object(discovery, "check_sdk"), \
                patch.object(discovery, "configure_example_logging"), \
                patch.object(discovery, "revo3_uses_motor_api", return_value=True), \
                patch.object(discovery, "get_protocol_display_name", return_value="Modbus"), \
                patch.object(sys, "argv", ["discover_devices.py"]), contextlib.redirect_stdout(io.StringIO()):
            if error is None:
                self.assertEqual(await discovery.main(), 0)
            else:
                with self.assertRaises(type(error)):
                    await discovery.main()
        manager.close.assert_awaited_once()
        if phase in ("close", "success"):
            hand.close.assert_awaited_once()

    async def test_success_closes_hand_and_manager(self):
        await self.check_failure("success", None)

    async def test_discovery_error_closes_manager(self):
        await self.check_failure("discover", RuntimeError("discovery failed"))

    async def test_cancelled_connect_closes_manager(self):
        await self.check_failure("connect", asyncio.CancelledError())

    async def test_hand_close_failure_still_closes_manager(self):
        await self.check_failure("close", RuntimeError("hand close failed"))


if __name__ == "__main__":
    unittest.main()
