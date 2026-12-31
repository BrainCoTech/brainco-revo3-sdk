"""Revo3-only main window using the current GUI structure."""

import sys
import time
import warnings
import logging
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QSpinBox,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .connection_panel import ConnectionPanel, run_in_new_loop
from .data_collector_panel import DataCollectorPanel
from .dfu_panel import DfuPanel
from .i18n import get_i18n, tr
from .motor_config_panel_revo3 import Revo3MotorConfigPanel
from .motor_control_panel_revo3 import Revo3MotorControlPanel
from .shared_data import SharedDataManager
from .shared_data import DEFAULT_MOTOR_FREQ, TOUCH_VIEW_FREQ
from .system_config_panel import SystemConfigPanel
from .teaching_panel import TeachingPanel
from .touch_panel_revo3 import Revo3TouchSubPanel
from .styles import COLORS, is_dark_mode, get_tab_stylesheet
from .runtime_support import export_support_bundle
from .sdk_adapter import INDEPENDENT_VISION_ONLY


sys.path.insert(0, str(Path(__file__).parent.parent))
from common_imports import baudrate_to_int, get_model_name, logger, revo3_uses_motor_api, sdk


def _touch_layout(device):
    return getattr(
        getattr(getattr(device, "hand", None), "touch", None),
        "layout",
        None,
    )


def _touch_module_count(layout) -> int:
    if layout is None:
        return 0
    try:
        return len(layout.modules)
    except Exception:
        return 0


class SupportExportWorker(QThread):
    def __init__(self, filename, snapshot, log_paths, parent):
        super().__init__(parent)
        self.filename = filename
        self.snapshot = snapshot
        self.log_paths = log_paths
        self.failed = False

    def run(self):
        try:
            export_support_bundle(self.filename, self.snapshot, self.log_paths)
        except Exception:
            self.failed = True
            logger.exception("Diagnostic export failed")


class DfuOverlay(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.hide()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 180))
        painter.setPen(QColor(255, 193, 7))
        font = painter.font()
        font.setPointSize(24)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignCenter, tr("dfu_overlay_warning"))

    def show_overlay(self, parent_widget):
        self.setParent(parent_widget)
        self.setGeometry(parent_widget.rect())
        self.raise_()
        self.show()

    def hide_overlay(self):
        self.hide()


class ControlSourceDialog(QDialog):
    """Monitor local SDK ownership without changing the selected feedback tab."""

    def __init__(self, window):
        super().__init__(window)
        self.host = window
        self.policy = 0
        self._previous = None
        self._teaching = False
        self.button = QPushButton()
        self.button.clicked.connect(self.show)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        inputs = QHBoxLayout()
        self.caption = QLabel()
        inputs.addWidget(self.caption)
        self.mode = QComboBox()
        self.mode.addItems(["", "", ""])
        self.mode.activated.connect(self.switch)
        inputs.addWidget(self.mode, 1)
        self.stop = QPushButton()
        self.stop.setStyleSheet(
            f"QPushButton {{background-color: {COLORS['danger_hover']}; color: white;}}"
            f"QPushButton:hover {{background-color: {COLORS['danger']};}}"
        )
        self.stop.setAutoDefault(False)
        self.stop.clicked.connect(self.request_stop)
        inputs.addWidget(self.stop)
        layout.addLayout(inputs)
        self.owner = QLabel()
        self.rates = QLabel()
        self.feedback = QLabel()
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.activity = QGroupBox()
        activity = QVBoxLayout(self.activity)
        for label in (self.owner, self.rates, self.feedback, self.info):
            activity.addWidget(label)
        layout.addWidget(self.activity)
        self.queued = QGroupBox()
        queued = QVBoxLayout(self.queued)
        self.submit = QLabel()
        self.stats = QLabel()
        queued.addWidget(self.stats)
        queued.addWidget(self.submit)
        limit_row = QHBoxLayout()
        self.current_limit = QLabel()
        limit_row.addWidget(self.current_limit, 1)
        self.limit = QSpinBox()
        self.limit.setRange(0, 1000)
        self.limit.setSuffix(" Hz")
        limit_row.addWidget(self.limit)
        self.apply = QPushButton()
        self.apply.clicked.connect(self.apply_limit)
        limit_row.addWidget(self.apply)
        queued.addLayout(limit_row)
        layout.addWidget(self.queued)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.update_texts()
        self.reset(False)

    def update_texts(self):
        self.setWindowTitle(tr("source_window"))
        self.caption.setText(tr("source_gui"))
        self.stop.setText(tr("software_e_stop"))
        self.activity.setTitle(tr("source_activity"))
        self.queued.setTitle(tr("source_queue"))
        self.submit.setText(tr("source_submit"))
        self.limit.setToolTip(tr("source_timeout"))
        self.info.setText(tr("source_info"))
        self.apply.setText(tr("source_limit"))
        for i, key in enumerate(("source_auto", "source_manual", "source_teach")):
            self.mode.setItemText(i, tr(key))
        self.button.setText(tr("source_window") + " · " + self.mode.currentText())

    def reset(self, connected):
        self.timer.stop()
        self.hide()
        self._previous = None
        self._teaching = False
        self.policy = 0
        self.mode.setCurrentIndex(0)
        self.limit.setValue(0)
        self.message.clear()
        self.button.setVisible(connected)
        panel = self.host.motor_panel_revo3
        panel.manual_commands.reset()
        panel.drag_updates.reset()
        self.host.teaching_panel.playback_commands.reset()
        self.update_texts()
        self.enable_inputs(False)
        if connected:
            self.refresh()
            self.timer.start(500)

    def enable_inputs(self, teaching):
        self._teaching = teaching
        tabs = self.host.tabs
        tabs.setTabEnabled(tabs.indexOf(self.host.motor_panel_revo3), not teaching and self.policy != 2)
        tabs.setTabEnabled(tabs.indexOf(self.host.teaching_panel), self.policy != 1)

    def _motion(self):
        return getattr(getattr(self.host.device, "hand", None), "motion", None)

    def _status(self):
        read = getattr(self._motion(), "control_status", None)
        return read() if callable(read) else None

    def request_stop(self):
        teaching = self.host.teaching_panel
        if teaching._state == teaching.STATE_PLAYING:
            teaching._on_stop()
        self.host.motor_panel_revo3.request_software_stop(True)

    def can_start_teaching(self):
        try:
            status = self._status()
        except Exception as error:
            self.host.statusbar.showMessage(str(error), 5000)
            return False
        if self.policy == 1 or self.host.motor_panel_revo3.manual_busy() or (status and status["owner_id"]):
            self.host.statusbar.showMessage(tr("source_busy"), 5000)
            return False
        return True

    def switch(self, index):
        panel = self.host.motor_panel_revo3
        try:
            if index == self.policy or not self.host.device:
                return
            status = self._status()
            if (self._teaching or self.host.teaching_panel.is_active() or panel.manual_busy()
                    or (status and status["owner_id"])):
                raise RuntimeError(tr("source_busy"))
            panel.switch_manual_input(index != 2)
            reset = getattr(self.host.device, "reset_control_inputs", None)
            if callable(reset):
                reset()
            self.policy = index
            self.enable_inputs(False)
            self.message.clear()
        except Exception as error:
            self.message.setText(str(error))
        finally:
            self.mode.setCurrentIndex(self.policy)
            self.update_texts()

    def apply_limit(self):
        try:
            self._motion().set_control_rate_hz(self.limit.value())
            self.message.clear()
            self.refresh()
        except Exception as error:
            self.message.setText(str(error))

    def refresh(self):
        panel, data = self.host.motor_panel_revo3, self.host.shared_data
        self.rates.setText(tr("source_rates").format(
            panel.manual_commands.fps(), self.host.teaching_panel.playback_commands.fps(),
            panel.drag_updates.fps(),
        ))
        self.feedback.setText(tr("source_feedback").format(data.get_motor_fps(), data.get_touch_fps()))
        try:
            status = self._status()
        except Exception as error:
            status = None
            self.message.setText(str(error))
        available = bool(status and callable(getattr(self._motion(), "set_control_rate_hz", None)))
        self.limit.setEnabled(available)
        self.apply.setEnabled(available)
        if not status:
            self.owner.setText(tr("source_legacy"))
            self.current_limit.setText("—")
            self.stats.setText("—")
            self._previous = None
            return
        source = status["source"] or tr("source_idle")
        self.owner.setText(f'{tr("source_owner")} · {source}  #{status["owner_id"]}')
        self.current_limit.setText(tr("source_limit_now").format(status["rate_limit_hz"]))
        now = time.monotonic()
        hz = 0.0
        if self._previous is None:
            self.limit.setValue(status["rate_limit_hz"])
        else:
            timestamp, owner, completed = self._previous
            if status["owner_id"] == owner and now > timestamp:
                hz = max(0, status["completed"] - completed) / (now - timestamp)
        self._previous = (now, status["owner_id"], status["completed"])
        ratio = status["replaced"] / status["submitted"] if status["submitted"] else 0.0
        self.stats.setText(tr("source_stats").format(hz=hz, ratio=ratio, **status))


class MainWindow(QMainWindow):
    def __init__(
        self,
        revo3_modbus=False,
        mock_type=None,
        vision_tactile_force_model_dir=None,
        vision_tactile_force_model_mode="none",
        canfd=None,
    ):
        super().__init__()
        self.i18n = get_i18n()
        self.i18n.language_changed.connect(self._on_language_changed)
        self.device = None
        self.slave_id = 126
        self.protocol = None
        self.revo3_modbus = revo3_modbus
        self.mock_type = mock_type
        self.canfd_arg = canfd
        self.vision_tactile_force_model_dir = vision_tactile_force_model_dir
        self.vision_tactile_force_model_mode = vision_tactile_force_model_mode
        self._handling_connection_lost = False
        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setSingleShot(True)
        self._reconnect_timer.timeout.connect(self._reconnect_after_cleanup)
        self._support_worker = None
        self.shared_data = SharedDataManager()
        self._last_fps_tuple = (0.0, 0.0, 0.0)
        self._setup_ui()
        self._setup_menu()
        self._setup_statusbar()
        self.shared_data.touch_latency_timer_hint.connect(
            self._on_touch_latency_timer_hint
        )
        self._update_texts()
        sdk_version = "Unknown"
        if sdk is not None:
            sdk_version = getattr(sdk, "__version__", "1.1.1")
        self.setWindowTitle(f"BC Revo3 SDK (v{sdk_version})")
        self.setMinimumSize(1000, 700)
        self.showMaximized()

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(16)

        self.connection_panel = ConnectionPanel(
            revo3_modbus=self.revo3_modbus,
            mock_type=self.mock_type,
            canfd=self.canfd_arg,
        )
        self.connection_panel.connected.connect(self._on_connected)
        self.connection_panel.about_to_disconnect.connect(self._on_about_to_disconnect)
        self.connection_panel.disconnected.connect(self._on_disconnected)
        self.connection_panel.can_disconnect = self._allow_disconnect
        main_layout.addWidget(self.connection_panel)

        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.ElideNone)
        self.tabs.setDocumentMode(False)
        self.tabs.setStyleSheet(get_tab_stylesheet(is_dark_mode()))
        self.tabs.currentChanged.connect(self._on_tab_changed)
        main_layout.addWidget(self.tabs, 1)

        self.motor_panel_revo3 = Revo3MotorControlPanel()
        self.motor_panel_revo3.sig_motion_error.connect(lambda message: self.statusbar.showMessage(message, 8000))
        self.tabs.addTab(self.motor_panel_revo3, "🎮 " + tr("motor_control"))

        self.config_panel_revo3 = Revo3MotorConfigPanel()
        self.config_panel_revo3.config_read.connect(self.motor_panel_revo3.apply_joint_config)
        self.tabs.addTab(self.config_panel_revo3, "⚙ " + tr("motor_config"))

        self.touch_panel = Revo3TouchPanel()
        self.tabs.addTab(self.touch_panel, "👆 " + tr("touch_sensor"))
        self.tabs.setTabVisible(self.tabs.indexOf(self.touch_panel), False)

        self.teaching_panel = TeachingPanel()
        self.teaching_panel.operation_changed.connect(self._on_teaching_operation)
        self.tabs.addTab(self.teaching_panel, "🎓 " + tr("teaching_mode"))

        self.dfu_panel = DfuPanel()
        self.dfu_panel.can_start = self._software_stop_settled
        self.dfu_panel.dfu_started.connect(self._on_dfu_started)
        self.dfu_panel.dfu_finished.connect(self._on_dfu_finished)
        dfu_index = self.tabs.addTab(self.dfu_panel, "🔄 " + tr("dfu_upgrade"))
        self.tabs.setTabVisible(dfu_index, False)

        self.config_panel = SystemConfigPanel()
        self.config_panel.software_stop_requested.connect(self.motor_panel_revo3.request_software_stop)
        self.motor_panel_revo3.stop_state_changed.connect(self.config_panel.show_software_stop)
        self.config_panel.can_interrupt_connection = self._software_stop_settled
        self.config_panel.can_change_canfd_baudrate = getattr(
            self.connection_panel, "can_disconnect", None
        )
        self.config_panel.verify_canfd_baudrate.connect(
            self._on_verify_canfd_baudrate
        )
        if hasattr(self.config_panel, "request_reconnect"):
            self.config_panel.request_reconnect.connect(self._on_request_reconnect)
        self.touch_panel.touch_layout_updated.connect(
            self.config_panel.update_touch_layout
        )
        self.tabs.addTab(self.config_panel, "\u2699 " + tr("system_config"))

        self.collector_panel = DataCollectorPanel()
        self.dfu_overlay = DfuOverlay()
        self.tabs.setEnabled(False)

    def _setup_menu(self):
        menubar = self.menuBar()
        self.file_menu = menubar.addMenu("File")
        self.exit_action = QAction("Exit", self)
        self.exit_action.setShortcut("Ctrl+Q")
        self.exit_action.triggered.connect(self.close)
        self.file_menu.addAction(self.exit_action)

        self.view_menu = menubar.addMenu("View")
        self.lang_menu = self.view_menu.addMenu("Language")
        lang_group = QActionGroup(self)
        lang_group.setExclusive(True)
        self.lang_en_action = QAction("English", self)
        self.lang_en_action.setCheckable(True)
        self.lang_en_action.setChecked(True)
        self.lang_en_action.triggered.connect(lambda: self.i18n.set_language("en"))
        lang_group.addAction(self.lang_en_action)
        self.lang_menu.addAction(self.lang_en_action)
        self.lang_zh_action = QAction("中文", self)
        self.lang_zh_action.setCheckable(True)
        self.lang_zh_action.triggered.connect(lambda: self.i18n.set_language("zh"))
        lang_group.addAction(self.lang_zh_action)
        self.lang_menu.addAction(self.lang_zh_action)

        self.tools_menu = menubar.addMenu("Tools")
        self.data_collector_action = QAction("📊 Data Collection...", self)
        self.data_collector_action.triggered.connect(self._show_data_collector)
        self.tools_menu.addAction(self.data_collector_action)

        self.help_menu = menubar.addMenu("Help")
        self.export_diagnostics_action = QAction(tr("export_diagnostics"), self)
        self.export_diagnostics_action.triggered.connect(self._export_diagnostics)
        self.help_menu.addAction(self.export_diagnostics_action)
        self.about_action = QAction("About", self)
        self.about_action.triggered.connect(self._show_about)
        self.help_menu.addAction(self.about_action)

    def _setup_statusbar(self):
        self.statusbar = QStatusBar()
        self.setStatusBar(self.statusbar)

        self.sources = ControlSourceDialog(self)
        self.teaching_panel.can_start = self.sources.can_start_teaching
        self.statusbar.addPermanentWidget(self.sources.button)
        self.fps_label = QLabel("")
        self.fps_label.setStyleSheet(
            "font-family: 'SF Mono', 'Segoe UI Mono', 'Roboto Mono', Menlo, Consolas, monospace; "
            "font-size: 11px; font-weight: 600; padding: 2px 8px; color: #10b981;"
        )
        self.statusbar.addPermanentWidget(self.fps_label)

        self.device_info_label = QLabel("")
        self.statusbar.addPermanentWidget(self.device_info_label)
        self.lang_btn = QPushButton("🌐 EN")
        self.lang_btn.setFixedWidth(60)
        self.lang_btn.clicked.connect(self._toggle_language)
        self.statusbar.addPermanentWidget(self.lang_btn)

    def _on_tab_changed(self, index):
        current_widget = self.tabs.widget(index)
        if self.shared_data and self.shared_data.data_collector:
            if current_widget == self.touch_panel and (
                getattr(self.device, "is_mock", False) or _touch_module_count(_touch_layout(self.device))
            ):
                self.shared_data.update_frequencies(0, TOUCH_VIEW_FREQ)
            else:
                self.shared_data.update_frequencies(DEFAULT_MOTOR_FREQ, 0)
        if hasattr(self, "fps_label"):
            self._update_fps_display()

    def _toggle_language(self):
        if self.i18n.current_language == "en":
            self.i18n.set_language("zh")
            self.lang_btn.setText("🌐 中")
        else:
            self.i18n.set_language("en")
            self.lang_btn.setText("🌐 EN")

    def _update_texts(self):
        self.sources.update_texts()
        self.export_diagnostics_action.setText(tr("export_diagnostics"))
        if self.device is None:
            self.statusbar.showMessage(tr("ready"))
        self._update_fps_display()

    def _on_language_changed(self, _lang):
        self._update_texts()
        for i in range(self.tabs.count()):
            panel = self.tabs.widget(i)
            if hasattr(panel, "update_texts"):
                panel.update_texts()
        for panel in [self.connection_panel, self.collector_panel]:
            if hasattr(panel, "update_texts"):
                panel.update_texts()
        names = [
            (self.motor_panel_revo3, "🎮 " + tr("motor_control")),
            (self.config_panel_revo3, "⚙ " + tr("motor_config")),
            (self.touch_panel, "👆 " + tr("touch_sensor")),
            (self.teaching_panel, "🎓 " + tr("teaching_mode")),
            (self.dfu_panel, "🔄 " + tr("dfu_upgrade")),
            (self.config_panel, "\u2699 " + tr("system_config")),
        ]
        for panel, name in names:
            if panel is None:
                continue
            idx = self.tabs.indexOf(panel)
            if idx >= 0:
                self.tabs.setTabText(idx, name)

    def _on_about_to_disconnect(self):
        self.sources.reset(False)
        self.shared_data.stop()

    def _on_teaching_operation(self, active):
        self.sources.enable_inputs(active)
        for panel in (self.config_panel_revo3, self.config_panel):
            self.tabs.setTabEnabled(self.tabs.indexOf(panel), not active)
        dfu_index = self.tabs.indexOf(self.dfu_panel)
        self.tabs.setTabEnabled(dfu_index, not active and self.tabs.isTabVisible(dfu_index))
        self.data_collector_action.setEnabled(not active)
        if self.motor_panel_revo3.device:
            self.motor_panel_revo3.set_teaching_active(active)

    def _software_stop_settled(self):
        if self.motor_panel_revo3._stop_pending:
            self.statusbar.showMessage(tr("software_stop_pending"), 5000)
            return False
        return True

    def _allow_disconnect(self):
        dfu_thread = getattr(self.dfu_panel, "_dfu_thread", None)
        if dfu_thread and dfu_thread.isRunning():
            self.statusbar.showMessage(tr("dfu_status_warning"), 5000)
            return False
        if not self._software_stop_settled():
            return False
        if self.motor_panel_revo3.stop_gesture_dance():
            self.statusbar.showMessage(tr("gesture_dance_stopping"), 5000)
            return False
        if self.collector_panel.is_collecting():
            self.collector_panel._stop_collection()
            self.statusbar.showMessage(tr("collector_stopping"), 5000)
            return False
        if self.motor_panel_revo3._servo_drag_has_control_work():
            self.motor_panel_revo3._stop_all_servo_drags()
            self.statusbar.showMessage(tr("compact_stopping"), 5000)
            return False
        if self.teaching_panel.is_active():
            self.teaching_panel._on_stop()
            self.statusbar.showMessage(tr("compact_stopping"), 5000)
            return False
        return True

    def _on_connected(self, device, slave_id, device_info, protocol_key, protocol):
        self._reconnect_timer.stop()
        self._handling_connection_lost = False
        self.device = device
        self.slave_id = slave_id
        self.protocol = protocol
        model = getattr(device_info, "model", None) if device_info else None
        if model and not revo3_uses_motor_api(model):
            QMessageBox.warning(self, "BC Revo3 SDK", "Connected hardware is not Revo3.")
            self.connection_panel._on_disconnect()
            return

        self.tabs.setEnabled(True)
        compact = getattr(device, "joint_count", None) in (13, 16)
        self.shared_data.set_device(device, slave_id, device_info)
        self.shared_data.connection_lost.connect(self._on_connection_lost)
        self.shared_data.fps_updated.connect(self._on_fps_updated)
        dfu_index = self.tabs.indexOf(self.dfu_panel)
        self.tabs.setTabVisible(dfu_index, not compact)
        self.tabs.setTabEnabled(dfu_index, not compact)

        touch_layout = _touch_layout(device)
        product_code = getattr(device_info, "product_code", None) if device_info else None
        supports_touch = (
            not compact
            and product_code not in INDEPENDENT_VISION_ONLY
            and (
                bool(getattr(device, "supports_touch", False))
                or _touch_module_count(touch_layout) > 0
            )
        )
        touch_tab_index = self.tabs.indexOf(self.touch_panel)
        if touch_tab_index >= 0:
            self.tabs.setTabVisible(touch_tab_index, supports_touch)

        port_name = self.connection_panel.last_reconnect_port or "unknown"
        self.shared_data.configure_serial_latency_hint(protocol_key, port_name)
        baud_str = ""
        if protocol_key == "modbus":
            last_baud = self.connection_panel.last_modbus_baudrate
            if last_baud is not None:
                baud_val = baudrate_to_int(last_baud)
                baud_str = f" @ {baud_val / 1000000:.1f}M bps"
        logger.info(f"Connected to Revo3 device: ID={slave_id}, Protocol={protocol}{baud_str}, Port={port_name}")

        if supports_touch:
            self.shared_data.start()
        else:
            self.shared_data.start(touch_freq=0)

        self.motor_panel_revo3.set_device(device, slave_id, device_info, self.shared_data)
        self.config_panel_revo3.set_device(device, slave_id, device_info, protocol, self.shared_data)
        self.teaching_panel.set_device(device, slave_id, device_info, self.shared_data)
        if touch_tab_index >= 0 and self.tabs.isTabVisible(touch_tab_index):
            self.touch_panel.set_device(device, slave_id, device_info, self.shared_data)
        else:
            self.touch_panel.clear_device()
        self.collector_panel.set_device(device, slave_id, device_info, self.shared_data, touch_available=supports_touch)
        if not compact:
            self.dfu_panel.set_device(device, slave_id, device_info, self.shared_data)
        self.config_panel.set_device(device, slave_id, device_info, protocol, self.shared_data)
        if hasattr(self.config_panel, "set_connection_info"):
            self.config_panel.set_connection_info(self.connection_panel.get_connection_info())

        self._update_device_info_statusbar()
        self._update_fps_display()
        sn = getattr(device_info, "serial_number", "") if device_info else ""
        self.statusbar.showMessage(f"Connected: {sn}")
        self.sources.reset(True)
        self.tabs.setCurrentIndex(self.tabs.indexOf(self.motor_panel_revo3))

    def _on_fps_updated(self, motor_fps: float, touch_fps: float, ui_fps: float):
        self._last_fps_tuple = (motor_fps, touch_fps, ui_fps)
        self._update_fps_display()

    def _on_touch_latency_timer_hint(
        self, actual_frequency: float, target_frequency: float, port_name: str
    ):
        message = tr("touch_latency_timer_hint").format(
            actual=actual_frequency,
            target=target_frequency,
            port=port_name,
        )
        self.statusbar.showMessage(message, 20000)

    def _update_fps_display(self):
        self.fps_label.setToolTip(tr("fps_read_tooltip"))
        if self.device is None:
            self.fps_label.setText("")
            return
        motor_fps, touch_fps, ui_fps = self._last_fps_tuple
        touch_tab_index = self.tabs.indexOf(self.touch_panel)
        supports_touch = touch_tab_index >= 0 and self.tabs.isTabVisible(touch_tab_index)

        motor_name = tr("fps_motor_prefix")
        touch_name = tr("fps_touch_prefix")
        ui_name = tr("fps_ui_prefix")

        parts = []
        current_widget = self.tabs.currentWidget()
        motor_fps_widgets = (
            self.motor_panel_revo3,
            self.config_panel_revo3,
            self.teaching_panel,
        )
        if current_widget in motor_fps_widgets:
            parts.append(f"{motor_name}: {motor_fps:.1f} Hz")
        elif current_widget == self.touch_panel and supports_touch:
            parts.append(f"{touch_name}: {touch_fps:.1f} Hz")
        if ui_fps > 0:
            parts.append(f"{ui_name}: {ui_fps:.1f} Hz")

        if not parts:
            self.fps_label.setText("")
            return

        self.fps_label.setText(" | ".join(parts))

    def _update_device_info_statusbar(self):
        if self.device is None:
            self.device_info_label.setText("")
            return
        device_info = self.shared_data.device_info
        protocol_key = self.connection_panel.protocol_key
        protocol = self.connection_panel.protocol
        baud_str = ""
        if protocol_key == "modbus":
            last_baud = self.connection_panel.last_modbus_baudrate
            if last_baud is not None:
                baud_val = baudrate_to_int(last_baud)
                if baud_val > 0:
                    if baud_val >= 1000000:
                        baud_str = f" ({baud_val // 1000000}M)"
                    else:
                        baud_str = f" ({baud_val // 100}K)"
        elif protocol_key == "canfd":
            baud_str = f" ({self.connection_panel.get_connection_info()['baudrate']})"

        code = getattr(device_info, "product_code", None)
        count = getattr(self.device, "joint_count", None)
        identity = " · ".join(part for part in (code, f"{count} DOF" if count else None) if part)
        self.device_info_label.setText(" | ".join(filter(None, (identity, f"ID: {self.slave_id}", f"{protocol}{baud_str}"))))

    def _on_disconnected(self):
        self.sources.reset(False)
        self._reconnect_timer.stop()
        self._handling_connection_lost = False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                self.shared_data.connection_lost.disconnect(self._on_connection_lost)
            except Exception:
                pass
            try:
                self.shared_data.fps_updated.disconnect(self._on_fps_updated)
            except Exception:
                pass
        self.shared_data.stop()
        self.shared_data.clear_device()
        self._last_fps_tuple = (0.0, 0.0, 0.0)
        self.fps_label.setText("")
        self.device = None
        self.slave_id = 126
        self.protocol = None
        for panel in [
            self.motor_panel_revo3,
            self.config_panel_revo3,
            self.teaching_panel,
            self.touch_panel,
            self.collector_panel,
            self.dfu_panel,
            self.config_panel,
        ]:
            if hasattr(panel, "clear_device"):
                panel.clear_device()
        self.device_info_label.setText("")
        self.statusbar.showMessage(tr("status_disconnected"))
        touch_tab_index = self.tabs.indexOf(self.touch_panel)
        if touch_tab_index >= 0:
            self.tabs.setTabVisible(touch_tab_index, False)
        self.tabs.setTabVisible(self.tabs.indexOf(self.dfu_panel), False)
        self.tabs.setEnabled(False)

    def _on_connection_lost(self):
        if self._handling_connection_lost:
            return
        self._handling_connection_lost = True
        self.statusbar.showMessage(tr("status_connection_lost") + " - 正在尝试自动重连...")
        self.connection_panel._on_disconnect()
        self._reconnect_timer.start(1500)

    def _reconnect_after_cleanup(self):
        if self.connection_panel.ctx is not None and self.connection_panel._on_disconnect() is False:
            self._reconnect_timer.start(250)
            return
        self.connection_panel.reconnect_last_device()

    def _on_verify_canfd_baudrate(self, baudrate, target_bps, serial_number):
        target_label = f"{target_bps // 1_000_000} Mbps"
        try:
            self.connection_panel.reconnect_at_canfd_baudrate(
                baudrate, target_bps, serial_number
            )
        except Exception as e:
            message = f"CANFD data rate {target_label} could not be verified: {e}"
            if self.connection_panel.ctx is None:
                self.connection_panel._on_connect_error(message)
            self.config_panel._log(message)
            self.statusbar.showMessage(message)
            QMessageBox.warning(self, "CANFD Baudrate Verification", message)
            return
        message = f"CANFD data rate verified at {target_label}"
        self.config_panel._log(message)
        self.statusbar.showMessage(message, 5000)

    def _on_request_reconnect(self, modbus_baudrate=None):
        if modbus_baudrate is not None:
            self.connection_panel.last_modbus_baudrate = modbus_baudrate
            baud_val = baudrate_to_int(modbus_baudrate)
            logger.info(f"Baudrate changed to {baud_val}. Reconnecting...")
        else:
            logger.info("Reconnection requested...")
        self.statusbar.showMessage("Baudrate changed. Automatically scanning and reconnecting in 2 seconds...")
        self.connection_panel._on_disconnect()
        self._reconnect_timer.start(2000)

    def _on_dfu_started(self):
        self.sources.reset(False)
        self.shared_data.stop()
        for panel in [
            self.motor_panel_revo3,
            self.config_panel_revo3,
            self.teaching_panel,
            self.touch_panel,
            self.collector_panel,
        ]:
            if hasattr(panel, "clear_device"):
                panel.clear_device()
        dfu_index = self.tabs.indexOf(self.dfu_panel)
        self.tabs.setCurrentIndex(dfu_index)
        for i in range(self.tabs.count()):
            if i != dfu_index:
                self.tabs.setTabEnabled(i, False)
        self.connection_panel.disconnect_btn.setEnabled(False)
        self.connection_panel.auto_detect_btn.setEnabled(False)
        self.statusbar.showMessage(tr("dfu_status_warning"))

    def _on_dfu_finished(self, success):
        for i in range(self.tabs.count()):
            self.tabs.setTabEnabled(i, True)
        self.connection_panel.disconnect_btn.setEnabled(True)
        self.connection_panel.auto_detect_btn.setEnabled(True)
        if success:
            self.statusbar.showMessage(tr("dfu_wait_reconnect"))
            # Auto-reconnect after 6 seconds to allow firmware to boot up completely
            self._reconnect_timer.start(6000)
        else:
            self.statusbar.showMessage(tr("dfu_failed"))

    def _show_data_collector(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("📊 Data Collection")
        dialog.resize(800, 600)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.collector_panel)
        dialog.exec()
        self.collector_panel.setParent(None)

    def _show_about(self):
        sdk_version = "Unknown"
        if sdk is not None:
            sdk_version = getattr(sdk, "__version__", "1.1.1")
        about_text = f"""
<h2>BC Revo3 SDK GUI</h2>
<p>Modern control interface for BrainCo Revo3 dexterous hands.</p>
<p><b>SDK Version:</b> v{sdk_version}</p>
<h3>Supported Protocols</h3>
<ul><li>Modbus/RS485</li><li>CANFD</li></ul>
<h3>Supported Devices</h3>
<ul><li>Revo3 Basic / Touch</li><li>Revo3 Pro / Touch</li><li>Revo3 Ultra / Touch / Vision Touch</li></ul>
<p style="color: #7f8c8d;">© 2015-2026 BrainCo Inc.</p>
        """
        msg = QMessageBox(self)
        msg.setWindowTitle("About BC Revo3 SDK")
        msg.setTextFormat(Qt.RichText)
        msg.setText(about_text)
        msg.setIcon(QMessageBox.Information)
        msg.exec()

    def _export_diagnostics(self):
        if self._support_worker is not None:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, tr("export_diagnostics"),
            f"revo3-support-{time.strftime('%Y%m%d-%H%M%S')}.zip", "ZIP (*.zip)",
        )
        if not filename:
            return
        if not filename.lower().endswith(".zip"):
            filename += ".zip"
            if Path(filename).exists() and QMessageBox.question(
                self, tr("export_diagnostics"), tr("diagnostics_replace").format(path=filename),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            ) != QMessageBox.Yes:
                return
        snapshot = {
            "connected": self.device is not None,
            "mock_type": self.mock_type,
            "connection": self.connection_panel.get_connection_info(),
            "device_labels": {key: label.text() for key, label in self.connection_panel.info_labels.items()},
            "fps": list(self._last_fps_tuple),
        }
        log_paths = []
        for handler in logging.getLogger().handlers:
            if isinstance(handler, logging.FileHandler):
                handler.flush()
                log_paths.extend(Path(handler.baseFilename + suffix) for suffix in ("", ".1", ".2")
                                 if Path(handler.baseFilename + suffix).is_file())
        self.export_diagnostics_action.setEnabled(False)
        self._support_worker = SupportExportWorker(filename, snapshot, log_paths, self)
        self._support_worker.finished.connect(self._on_support_export_finished)
        self._support_worker.start()

    def _on_support_export_finished(self):
        worker = self._support_worker
        self._support_worker = None
        self.export_diagnostics_action.setEnabled(True)
        if worker.failed:
            QMessageBox.warning(self, tr("export_diagnostics"), tr("diagnostics_failed"))
        else:
            self.statusbar.showMessage(tr("diagnostics_saved") + worker.filename, 10000)
        worker.deleteLater()

    def closeEvent(self, event):
        if not self._allow_disconnect():
            event.ignore()
            return
        if self._support_worker is not None:
            self.statusbar.showMessage(tr("diagnostics_wait"), 5000)
            event.ignore()
            return
        if not self.connection_panel.shutdown_worker():
            self.connection_panel.status_label.setText("Stopping connection task...")
            event.ignore()
            return
        self.sources.reset(False)
        self._reconnect_timer.stop()
        self.shared_data.stop()
        time.sleep(0.1)
        for panel in [
            self.motor_panel_revo3,
            self.config_panel_revo3,
            self.teaching_panel,
            self.touch_panel,
            self.collector_panel,
        ]:
            if hasattr(panel, "clear_device"):
                panel.clear_device()
        if self.connection_panel.ctx:
            try:
                ctx = self.connection_panel.ctx
                if hasattr(ctx, "close"):
                    run_in_new_loop(lambda: ctx.close())
            except Exception as e:
                print(f"Error closing device on exit: {e}")
            self.connection_panel.ctx = None
        self.device = None
        event.accept()


class Revo3TouchPanel(Revo3TouchSubPanel):
    def _on_fps_updated(self, _motor_fps, touch_fps, _ui_fps):
        self.update_fps(touch_fps)

    def set_device(self, device, slave_id, device_info=None, shared_data=None):
        super().set_device(device, slave_id, device_info, shared_data)
        self.device_info = device_info
        self.shared_data = shared_data
        if shared_data:
            shared_data.touch_updated.connect(self.enqueue_data)
            shared_data.fps_updated.connect(self._on_fps_updated)

    def clear_device(self):
        super().clear_device()
        if getattr(self, "shared_data", None):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                try:
                    self.shared_data.touch_updated.disconnect(self.enqueue_data)
                except Exception:
                    pass
                try:
                    self.shared_data.fps_updated.disconnect(self._on_fps_updated)
                except Exception:
                    pass
        self.device_info = None
        self.shared_data = None
