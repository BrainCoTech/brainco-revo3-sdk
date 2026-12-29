"""Check session overrides against SDK 2.3 without opening hardware."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python" / "revo3"))
import touch_hybrid
import touch_sensor


class TouchOverrides(unittest.IsolatedAsyncioTestCase):
    def test_ut1_regions(self):
        modules = touch_sensor.build_standard_layout("UT1").modules
        self.assertEqual([m.module_id for m in modules], list(range(11)))
        self.assertEqual([m.region_index for m in modules], [0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4])
        self.assertEqual([m.layout_id for m in modules], [
            "pressure_array_palm_36", "pressure_array_thumb_tip_31", "pressure_array_thumb_pad_57",
        ] + ["pressure_array_fingertip_21", "pressure_array_finger_pad_52"] * 4)

    def test_compact_and_physical_array_counts(self):
        for name in ("UV3", "UV4", "force_torque_high_density_matrix"):
            for counts in ([118, 22, 23, 24, 25, 26], [118, 0, 22, 0, 23, 0, 24, 0, 25, 0, 26]):
                layout = touch_sensor.build_standard_layout(name, counts)
                self.assertEqual({m.module_id: m.point_count for m in layout.modules if m.module_id % 2 == 0},
                                 {0: 118, 2: 22, 4: 23, 6: 24, 8: 25, 10: 26})
            for counts in (None, [118], [201] + [27] * 5, [118] + [0] * 5, [118] + [121] * 5):
                with self.assertRaises(ValueError):
                    touch_sensor.build_standard_layout(name, counts)

    async def test_read_mode_restored_on_snapshot_error(self):
        original = touch_hybrid.sdk.TouchReadMode.PointArray
        touch = SimpleNamespace(
            layout=touch_hybrid.build_force_torque_pressure_array_layout(),
            set_layout=AsyncMock(), enabled_mask=AsyncMock(return_value=0),
            read_mode=AsyncMock(return_value=original), value_mode=AsyncMock(return_value=2),
            set_read_mode=AsyncMock(), snapshot=AsyncMock(side_effect=RuntimeError("read failed")),
        )
        info = SimpleNamespace(serial_number="mock", hand_side="Right", model="UF3")
        hand = SimpleNamespace(device_info=info, touch=touch)
        manager = SimpleNamespace(connect_auto=AsyncMock(return_value=hand), close=AsyncMock())
        args = SimpleNamespace(protocol="auto", port=None, slave_id=None, count=0, test_modes=True, test_tare=False)
        with patch.object(touch_hybrid.sdk, "Manager", return_value=manager):
            with self.assertRaisesRegex(RuntimeError, "read failed"):
                await touch_hybrid.run(args)
        self.assertEqual(touch.set_read_mode.await_count, 2)
        touch.set_read_mode.assert_awaited_with(original)

    async def test_explicit_counts_skip_hardware_count_reads(self):
        counts = [118, 0, 22, 0, 27, 0, 27, 0, 27, 0, 27]
        touch = SimpleNamespace(
            layout=touch_sensor.build_standard_layout("UV3", counts),
            set_layout=AsyncMock(), enabled_mask=AsyncMock(return_value=0),
            point_counts=AsyncMock(side_effect=AssertionError("unexpected point count read")),
            value_mode=AsyncMock(return_value=2), snapshot=AsyncMock(return_value=SimpleNamespace(modules=[])),
        )
        hand = SimpleNamespace(touch=touch, close=AsyncMock())
        manager = SimpleNamespace(connect_auto=AsyncMock(return_value=hand), close=AsyncMock())
        with patch.object(sys, "argv", ["touch_sensor.py", "--layout", "UV3", "--count", "1",
                                        "--point-counts", ",".join(map(str, counts))]):
            args = touch_sensor.parse_args()
        with patch.object(touch_sensor.sdk, "Manager", return_value=manager):
            await touch_sensor.run(args)
        touch.point_counts.assert_not_awaited()
        touch.set_layout.assert_awaited_once()
        touch.snapshot.assert_awaited_once()
