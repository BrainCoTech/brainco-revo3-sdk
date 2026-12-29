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

    def test_ut2_layout_and_stream_change_together(self):
        panel = Revo3TouchSubPanel()
        self.addCleanup(panel.deleteLater)
        manager = SharedDataManager()
        self.addCleanup(manager.clear_device)
        for profile, palm, total in [("UT2", 118, 388), ("UT2-DV2", 53, 323), ("UT2", 118, 388)]:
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
