"""Check session overrides without opening hardware."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python" / "revo3"))
import touch_config
import touch_read


class TouchOverrides(unittest.IsolatedAsyncioTestCase):
    def test_product_layouts(self):
        self.assertIsNone(touch_read.build_manual_modules("auto", None))
        tip = touch_read.sdk.TouchRegion.Fingertip
        pad = touch_read.sdk.TouchRegion.FingerPad
        palm = touch_read.sdk.TouchRegion.Palm
        for product in touch_read.PRODUCTS:
            with self.subTest(product=product):
                count = 0 if product == "UF1" else 11 if product in ("UT1", "UT2") else 6
                modules = touch_read.build_manual_modules(product, list(range(10, 10 + count)))
                expected = 5 if product == "UF1" else 11 if product in ("UF2", "UF3", "UT1", "UT2") else 6
                self.assertEqual(len(modules), expected)
                self.assertEqual(len({(m.region, m.region_index) for m in modules}), expected)
                if product != "UF1":
                    self.assertEqual((modules[-1].region, modules[-1].region_index), (palm, 0))
                if product in ("UF1", "UF2", "UF3"):
                    self.assertEqual([(m.region, m.region_index, m.point_count) for m in modules[:5]],
                                     [(tip, i, 48 if product == "UF3" else 0) for i in range(5)])
                if product.startswith("UV"):
                    self.assertEqual([(m.region, m.region_index, m.point_count) for m in modules[:5]],
                                     [(pad, i, 10 + i) for i in range(5)])
                if product in ("UT1", "UT2"):
                    self.assertEqual([(m.region, m.region_index, m.point_count) for m in modules[:10]],
                                     [(r, i, 10 + 2*i + offset) for i in range(5) for offset, r in enumerate((tip, pad))])

    def test_invalid_manual_counts(self):
        for product, counts in (("auto", [1]), ("uv1-uv2", None), ("PT1", [1]*6),
                                ("UV3", [1]*11), ("UV3", None), ("UF1", [1]),
                                ("UT1", [1]*6), ("UV3", [0]*6),
                                ("UV3", [-1]*6), ("UV3", [201]*6)):
            with self.subTest(product=product, counts=counts):
                with self.assertRaises(ValueError):
                    touch_read.build_manual_modules(product, counts)

    async def test_read_mode_restored_on_snapshot_error(self):
        original = touch_config.sdk.TouchReadMode.PointArray
        touch = SimpleNamespace(
            layout=SimpleNamespace(modules=[SimpleNamespace(value_mode_available=False)]),
            set_layout=AsyncMock(), enabled_mask=AsyncMock(return_value=0),
            read_mode=AsyncMock(side_effect=[
                original, touch_config.sdk.TouchReadMode.LegacyForceSummary, original,
            ]),
            set_read_mode=AsyncMock(), snapshot=AsyncMock(side_effect=RuntimeError("read failed")),
        )
        args = SimpleNamespace(count=0, test_modes=True, test_tare=False)
        with self.assertRaisesRegex(RuntimeError, "read failed"):
            await touch_config.check_config(touch, args)
        self.assertEqual(touch.set_read_mode.await_count, 2)
        touch.set_read_mode.assert_awaited_with(original)

    async def test_explicit_counts_skip_hardware_count_reads(self):
        counts = [22, 27, 27, 27, 27, 118]
        touch = SimpleNamespace(
            layout=SimpleNamespace(regions=[], modules=[SimpleNamespace(
                module_id=2, region=touch_read.sdk.TouchRegion.FingerPad, region_index=0,
                point_count=22, signals=[], value_mode_available=False,
            )]),
            set_layout=AsyncMock(), enabled_mask=AsyncMock(return_value=0),
            point_counts=AsyncMock(side_effect=AssertionError("unexpected point count read")),
            snapshot=AsyncMock(return_value=SimpleNamespace(sequence=1, modules=[])),
        )
        hand = SimpleNamespace(device_info=SimpleNamespace(product_code="UV3"), touch=touch, close=AsyncMock())
        manager = SimpleNamespace(connect_auto=AsyncMock(return_value=hand), close=AsyncMock())
        with patch.object(sys, "argv", ["touch_read.py", "--layout", "UV3", "--count", "1",
                                        "--point-counts", ",".join(map(str, counts))]):
            args = touch_read.parse_args()
        with patch.object(touch_read.sdk, "Manager", return_value=manager):
            await touch_read.run(args)
        touch.point_counts.assert_not_awaited()
        touch.set_layout.assert_awaited_once()
        product, modules = touch.set_layout.await_args.args
        self.assertEqual(product, "UV3")
        self.assertEqual([module.point_count for module in modules], counts)
        touch.snapshot.assert_awaited_once()
