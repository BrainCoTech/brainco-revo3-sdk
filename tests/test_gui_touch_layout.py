"""Verify UT2 layout changes with offline Qt widgets."""

import asyncio
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))

from PySide6.QtWidgets import QApplication
from gui.mock_device import MockHand
from gui.shared_data import SharedDataManager
from gui.touch_panel_revo3 import Revo3TouchSubPanel


class TouchLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_palm_frame_expands_legacy_layout_until_reconnect(self):
        from gui.mock_device import MockHand

        panel = Revo3TouchSubPanel()
        self.addCleanup(panel.deleteLater)
        panel.device, panel.slave_id = MockHand("UT1"), 1
        asyncio.run(panel._fetch_touch_layout())
        self.assertEqual(panel.detail_charts[0].point_count, 36)
        frame = MockHand("UT1-451").touch_frame()
        panel.update_data(frame)
        chart = panel.detail_charts[0]
        self.assertIsNone(chart.coord_map)
        self.assertEqual(chart.current_values, frame.modules[0])
        self.assertEqual(chart.point_count, 71)
        panel.update_data(frame)
        self.assertIs(panel.detail_charts[0], chart)
        asyncio.run(panel._fetch_touch_layout())
        self.assertEqual(panel.detail_charts[0].point_count, 36)

    def test_main_link_mock_profiles(self):
        from gui.mock_device import MockHand
        from gui.shared_data import SharedDataManager

        panel = Revo3TouchSubPanel()
        self.addCleanup(panel.deleteLater)
        manager = SharedDataManager()
        self.addCleanup(manager.clear_device)
        for code, palm, total, tips in [
            ("UT1", 36, 416, None), ("UT1-451", 71, 451, None), ("UT2", 118, 388, None), ("UT2-323", 53, 323, None),
            ("UF1", None, 0, 0), ("UF2", 71, 336, 0), ("UF3", 71, 576, 48),
            ("UV1", 71, 336, None), ("UV2", 71, 336, None),
            ("UV3", 118, 248, None), ("UV4", 118, 248, None),
        ]:
            with self.subTest(code=code):
                hand = MockHand(code)
                info = hand._device_info()
                self.assertEqual(info.product_code, code[:3])
                manager.set_device(hand, 1, info)
                panel.device, panel.slave_id, panel._hand_side = hand, 1, info.hand_side
                asyncio.run(panel._fetch_touch_layout())
                modules = hand.touch_layout.modules
                ids = {m.module_id for m in modules}
                arrays = set(range(11)) if code.startswith("UT") else set(range(0, 11, 2))
                if code == "UF1":
                    arrays = set()
                force_ids = set(range(5)) if code == "UF1" else set(range(1, 11, 2)) if tips is not None else set()
                self.assertEqual(ids, arrays | force_ids)
                self.assertEqual(asyncio.run(hand.get_all_touch_modules_enabled(1)), sum(1 << i for i in ids))
                self.assertEqual({i for i, c in enumerate(panel.detail_charts) if c is not None}, arrays)
                self.assertEqual(len(panel.fingertip_force_torque_force_torque_cards), len(force_ids))
                manager._emit_updates()
                for frame in (manager.get_latest_revo3_touch(), asyncio.run(hand.get_all_touch_data(1))):
                    panel.update_data(frame)
                    self.assertEqual(sum(map(len, frame.modules)), total)
                    self.assertEqual({m.module_id for m in frame.force_torque_modules}, force_ids)
                    for m in frame.force_torque_modules:
                        self.assertEqual(len(m.points), tips)
                        self.assertGreater(m.resultant_force_mn, 0)
                    for m in modules:
                        self.assertEqual(len(frame.modules[m.module_id]), m.point_count)
                    for mid in arrays - {0}:
                        chart = panel.detail_charts[mid]
                        self.assertEqual(chart.current_values, frame.modules[mid])
                        self.assertEqual(len(set(chart.coord_map)), len(frame.modules[mid]))
                    if palm:
                        chart = panel.detail_charts[0]
                        self.assertEqual(chart.point_count, palm)
                        self.assertEqual(chart.current_values, frame.modules[0])
                        chart.add_data(frame.modules[0])
                        self.assertEqual(chart._data_2d[chart._get_coords(palm - 1)], frame.modules[0][-1])
                manager.clear_device()
        for code in ("UV5", "UV6", "PT1", "DT1"):
            self.assertFalse(MockHand(code).supports_touch)
            self.assertFalse(MockHand(code).touch_layout.modules)

    def test_finger_grids_preserve_channels_on_both_hands(self):
        from gui.mock_device import MockHand

        panel = Revo3TouchSubPanel()
        self.addCleanup(panel.deleteLater)
        panel.device, panel.slave_id = MockHand("UT2"), 1
        right = {}
        for side in (1, 0, None):
            panel._hand_side = side
            asyncio.run(panel._fetch_touch_layout())
            for mid, chart in enumerate(panel.detail_charts[1:], 1):
                if side is None:
                    self.assertIsNone(chart.coord_map)
                    continue
                self.assertEqual(len(set(chart.coord_map)), chart.point_count)
                chart.add_data(list(range(chart.point_count)))
                for i, (row, col) in enumerate(chart.coord_map):
                    self.assertEqual(chart._data_2d[row, col], i)
                    self.assertEqual(chart._cell_text(i, "7"), f"#{i}  7")
                    if side == 0:
                        other = i
                        if mid == 2 and i >= 18:
                            other = 18 + (i - 18 + 2) % 4
                        self.assertEqual(right[mid][other], (row, chart.cols - 1 - col))
                if side == 1:
                    right[mid] = chart.coord_map

    def test_detected_force_tips_with_5000_pads(self):
        from gui.mock_device import MockHand

        # Exercise detected module metadata without assigning a new product code.
        hand = MockHand("UF3")
        hand.has_high_density_matrix_touch = True
        hand.matrix_counts = [118, 0, 22] + [0, 27] * 4
        panel = Revo3TouchSubPanel()
        self.addCleanup(panel.deleteLater)
        panel.device, panel.slave_id, panel._hand_side = hand, 1, 1
        asyncio.run(panel._fetch_touch_layout())
        self.assertTrue(panel.is_hybrid)
        frame = hand.touch_frame()
        frame.force_torque_modules.reverse()
        panel.update_data(frame)
        cards = panel.fingertip_force_torque_force_torque_cards
        self.assertEqual(len(cards), 5)
        for m in frame.force_torque_modules:
            card = cards[m.module_id // 2]
            self.assertIn(f"{m.resultant_force_mn:+.1f}", card.fn_lbl.text())
            self.assertEqual(card.heatmap.point_count, 48)
            self.assertEqual(card.heatmap.current_values, m.points)
        for mid in range(0, 11, 2):
            chart = panel.detail_charts[mid]
            self.assertEqual(chart.current_values, frame.modules[mid])
            self.assertEqual(len(set(chart.coord_map)), hand.matrix_counts[mid])
        frame.force_torque_modules.pop()
        panel.update_data(frame)
        self.assertIn("Offline", panel.sensor_labels[1].text())
        self.assertEqual(cards[0].fn_lbl.text(), "Fn: —")
        self.assertFalse(any(cards[0].heatmap.current_values))
        self.assertIn("Ready", cards[1].status_lbl.text())
        frame.force_torque_modules.clear()
        panel.update_data(frame)
        for card in cards:
            self.assertIn("No data", card.status_lbl.text())
        panel.update_data(hand.touch_frame())
        for card in cards:
            self.assertIn("Ready", card.status_lbl.text())
            self.assertTrue(any(card.heatmap.current_values))

        # A separately detected palm must retain its own array family.
        layout = hand.touch_layout
        palm = next(m for m in layout.modules if m.module_id == 0)
        palm.layout_id = "pressure_array_palm_36"
        palm.point_count = 36
        panel._active_touch_layout = layout
        panel.has_pressure_array_touch = True
        self.assertEqual(len(panel._get_module_chart_config("Palm")[3]), 36)
        self.assertEqual(len(panel._get_module_chart_config("ThumbPad")[3]), 22)

    def test_palm_projection_preserves_channels_and_mirrors_only_columns(self):
        from gui.mock_device import MockHand

        panel = Revo3TouchSubPanel()
        self.addCleanup(panel.deleteLater)
        panel.device, panel.slave_id = MockHand("UT2"), 1
        for side in (1, 0, None):
            panel._hand_side = side
            asyncio.run(panel._fetch_touch_layout())
            chart = panel.detail_charts[0]
            if side is None:
                self.assertIsNone(chart.coord_map)
                continue
            self.assertEqual(len(set(chart.coord_map)), 118)
            values = list(range(1, 119))
            chart.add_data(values)
            for i, (row, col) in enumerate(chart.coord_map):
                self.assertTrue(0 <= row < 17 and 0 <= col < 15)
                self.assertEqual(chart._data_2d[row, col], values[i])
            if side == 1:
                right = chart.coord_map
                self.assertEqual([right[i] for i in (31, 33, 104)], [(9, 2), (8, 0), (1, 5)])
            else:
                self.assertEqual(chart.coord_map, tuple((r, 14 - c) for r, c in right))
            self.assertEqual(chart.text_items[104].textItem.toPlainText(), "#104  105")
            chart.clear()
            self.assertEqual(chart.text_items[31].textItem.toPlainText(), "#31  –")

    def test_ut2_layout_and_stream_change_together(self):
        panel = Revo3TouchSubPanel()
        self.addCleanup(panel.deleteLater)
        manager = SharedDataManager()
        self.addCleanup(manager.clear_device)
        for profile, palm, total in [("UT2", 118, 388), ("UT2-323", 53, 323), ("UT2-DV2", 53, 323), ("UT2", 118, 388)]:
            with self.subTest(profile=profile):
                device = MockHand(profile)
                manager.set_device(device, 1, device._device_info())
                panel.device, panel.slave_id = device, 1
                asyncio.run(panel._fetch_touch_layout())
                chart = panel.detail_charts[0]
                self.assertEqual(chart.point_count, palm)
                self.assertIsNone(chart.coord_map)
                expected = [palm, 56, 22, 21, 27, 21, 27, 21, 27, 21, 27]
                self.assertEqual([c.point_count for c in panel.detail_charts], expected)
                manager._emit_updates()
                frame = manager.get_latest_revo3_touch()
                counts = asyncio.run(device.get_touch_module_point_counts(1))
                self.assertEqual(counts, expected)
                self.assertEqual(list(map(len, frame.modules)), counts)
                self.assertEqual(sum(counts), total)
                panel.update_data(frame)
                chart.add_data(frame.modules[0])
                self.assertEqual(chart.current_values, frame.modules[0])
                row, col = chart._get_coords(palm - 1)
                self.assertGreater(chart._data_2d[row, col], 0)
