"""Temperature displays must follow firmware protection feedback."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication
from gui.i18n import get_i18n, tr
from gui.motor_control_panel_revo3 import (
    DIAG_COLOR_OK,
    DeviceInfoPanel,
    MitMotorRow,
    Revo3MotorControlPanel,
    Revo3MotorSlider,
    has_motor_over_temperature,
    motor_diag_color_and_text,
)


class TemperatureDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def widget(self, factory, *args):
        widget = factory(*args)
        self.addCleanup(self.dispose, widget)
        return widget

    @staticmethod
    def dispose(widget):
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(widget, QEvent.DeferredDelete)

    def test_temperature_alone_does_not_report_protection(self):
        for temperature in (30, 45, 59, 60, 104, 105, 106):
            with self.subTest(temperature=temperature):
                color, _, text, faults = motor_diag_color_and_text(temperature, 0)
                self.assertEqual(color, DIAG_COLOR_OK)
                self.assertEqual(text, f"{temperature}°")
                self.assertEqual(faults, [])

    def test_firmware_fault_is_reported_at_any_temperature(self):
        for temperature in (30, 60, 105):
            color, _, text, faults = motor_diag_color_and_text(temperature, 1 << 3)
            self.assertNotEqual(color, DIAG_COLOR_OK)
            self.assertIn("Over Temp", faults)
            self.assertEqual(text, "⚠")

    def test_fault_detection_respects_active_joint_count(self):
        self.assertFalse(has_motor_over_temperature(None, 21))
        self.assertFalse(has_motor_over_temperature([], 21))
        self.assertFalse(has_motor_over_temperature([1, 1 << 8, 1 << 9], 21))
        for joint_count in (13, 16, 21):
            errors = [0] * joint_count + [1 << 3]
            self.assertFalse(has_motor_over_temperature(errors, joint_count))
            errors[joint_count - 1] = 1 << 3
            self.assertTrue(has_motor_over_temperature(errors, joint_count))

    def test_info_panel_color_uses_fault_feedback(self):
        panel = self.widget(DeviceInfoPanel)
        for temperature in (60, 105, 106):
            panel.update_info(temps=[temperature] * 21, errors=[0] * 21)
            self.assertEqual(panel.lbl_temp.styleSheet(), "")
            self.assertIn(str(temperature), panel.lbl_temp.text())
        panel.update_info(temps=[30] * 21, errors=[1 << 3] + [0] * 20)
        self.assertIn("#e74c3c", panel.lbl_temp.styleSheet())
        self.assertNotIn(tr("no_errors"), panel.lbl_errors.text())
        panel.update_info(temps=[30] * 21, errors=[0] * 21)
        self.assertEqual(panel.lbl_temp.styleSheet(), "")

    def test_motor_tooltips_explain_internal_temperature(self):
        for factory in (Revo3MotorSlider, MitMotorRow):
            row = self.widget(factory, 0, lambda *args: None)
            for fault in (0, 1 << 3):
                row.update_diagnostics(60, True, fault)
                tooltip = row.diag_label.toolTip()
                self.assertIn("105", tooltip)
                self.assertIn(tr("drive_temperature"), tooltip)
                self.assertIn(tr("drive_temperature_tooltip"), tooltip)

    def test_explanation_is_localized_without_changing_preferences(self):
        i18n = get_i18n()
        original_language = i18n._current_language
        self.addCleanup(setattr, i18n, "_current_language", original_language)
        panel = self.widget(DeviceInfoPanel)
        for language in ("en", "zh"):
            i18n._current_language = language
            panel.update_texts()
            tooltip = panel.lbl_temp.toolTip()
            self.assertIn("105", tooltip)
            self.assertEqual(tooltip, tr("drive_temperature_tooltip"))
            self.assertNotEqual(tr("overheat"), "overheat")

    def test_toolbar_keeps_protection_when_temperature_is_missing(self):
        panel = self.widget(Revo3MotorControlPanel)
        panel._update_diag_ui(True, "test", (1 << 21) - 1,
                              [], [1 << 3] + [0] * 20)
        self.assertIn(tr("overheat"), panel.lbl_diag_result.text())
        self.assertIn("N/A", panel.lbl_diag_result.text())

    def test_toolbar_uses_fault_feedback_and_clears_recovered_fault(self):
        panel = self.widget(Revo3MotorControlPanel)
        for temperature, fault in ((60, 0), (105, 0), (30, 1 << 3), (30, 0)):
            panel._update_diag_ui(True, "test", (1 << 21) - 1,
                                  [temperature] * 21, [fault] + [0] * 20)
            self.assertEqual(tr("overheat") in panel.lbl_diag_result.text(), bool(fault))


if __name__ == "__main__":
    unittest.main()
