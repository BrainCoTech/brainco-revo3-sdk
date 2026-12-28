"""Internationalization Support Module"""

from PySide6.QtCore import QObject, Signal, QSettings


class I18n(QObject):
    """Internationalization Manager"""

    language_changed = Signal(str)

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        super().__init__()
        self._initialized = True
        # Keep the historical application key so existing GUI preferences survive SDK upgrades.
        self._settings = QSettings("BrainCo", "StarkSDK")
        # Load saved language preference, default to "en"
        saved_lang = self._settings.value("language", "en")
        self._current_language = saved_lang if saved_lang in ("en", "zh") else "en"
        self._translations = {
            "en": TRANSLATIONS_EN,
            "zh": TRANSLATIONS_ZH
        }

    @property
    def current_language(self):
        return self._current_language

    def set_language(self, lang: str):
        """Set language and persist preference"""
        if lang in self._translations:
            self._current_language = lang
            self._settings.setValue("language", lang)
            self.language_changed.emit(lang)

    def translate(self, key: str) -> str:
        """Get translated text"""
        translations = self._translations.get(self._current_language, TRANSLATIONS_EN)
        return translations.get(key, key)


# English translations aligned with SDK 2.x public API & models
TRANSLATIONS_EN = {
    "export_diagnostics": "Export Diagnostics...",
    "diagnostics_failed": "Could not save the diagnostic ZIP. Check the destination and application log.",
    "diagnostics_saved": "Diagnostics saved: ",
    "diagnostics_replace": "The file already exists. Replace it?\n{path}",
    "diagnostics_wait": "Please wait for the diagnostic export to finish, then close again.",
    # Main window
    "app_title": "BC Revo3 SDK GUI",
    "menu_file": "File",
    "menu_help": "Help",
    "menu_exit": "Exit",
    "menu_about": "About",
    "menu_language": "Language",
    "lang_english": "English",
    "lang_chinese": "中文",
    "status_disconnected": "Disconnected",
    "status_connected": "Connected",
    "ready": "Ready",

    # About dialog
    "about_title": "About BC Revo3 SDK GUI",
    "about_text": (
        "BC Revo3 SDK GUI Tool\n\n"
        "Supported Protocols:\n"
        "- Modbus/RS485\n"
        "- CANFD\n\n"
        "Supported Devices:\n"
        "- Revo3 Basic / Revo3 Basic Touch\n"
        "- Revo3 Pro / Revo3 Pro Touch\n"
        "- Revo3 Ultra / Revo3 Ultra Touch / Revo3 Ultra VisionTouch\n\n"
        "© 2026 BrainCo"
    ),

    # Connection panel
    "connection_settings": "Connection Settings",
    "connection_info": "Connection Info",
    "protocol": "Protocol",
    "modbus_params": "RS485 Parameters",
    "serial_port": "Serial Port",
    "port": "Port",
    "baudrate": "Baudrate",
    "baud": "Baud",
    "slave_id": "Slave ID",
    "id": "ID",
    "can_params": "CANFD Parameters",
    "adapter": "Adapter",
    "channel": "Channel",
    "btn_connect": "Connect",
    "btn_disconnect": "Disconnect",
    "btn_auto_detect": "🔍 Auto Detect",
    "status_connecting": "Connecting...",
    "status_connect_failed": "Connection failed",
    "error_sdk_not_installed": "Error: bc_revo3_sdk not installed",
    "error_not_implemented": "Error: {protocol} not implemented",

    # Motor control panel
    "motor_control": "Motor Control",
    "motor_config": "Joint Configuration",
    "control_mode": "Control Mode",
    "mode": "Mode",
    "mode_position": "Position",
    "mode_speed": "Velocity",
    "or_speed": "or Velocity",
    "speed_priority_tooltip": "If > 0, velocity profile will override duration (ms)",
    "mode_current": "Current",
    "mode_torque": "Torque",
    "finger_control": "Finger Control",
    "finger_thumb": "Thumb",
    "finger_index": "Index",
    "finger_middle": "Middle",
    "finger_ring": "Ring",
    "finger_pinky": "Pinky",
    "current": "Current",
    "global_control": "Global Control",
    "btn_open_all": "Open All",
    "btn_close_all": "Close All",
    "btn_stop_all": "Stop All",
    "btn_zero_all": "Zero All",

    # Touch sensor panel
    "touch_sensor": "Touch Sensor",
    "touch_control": "Touch Control",
    "btn_enable_touch": "Enable Touch",
    "btn_calibrate": "Calibrate",
    "btn_reset": "Reset",
    "btn_read_touch_enabled": "Read Enable State",
    "btn_read_touch_snapshot": "Read Snapshot",
    "btn_enable_all_touch": "Enable All",
    "btn_disable_all_touch": "Disable All",
    "btn_read_module_sns": "Read SN",
    "btn_read_point_counts": "Read Point Counts",
    "btn_read_mode": "Read Value Mode",
    "btn_read_pressure_array_mode": "Read Pressure Array Value Mode",
    "btn_read_tare_status": "Read Tare State",
    "btn_touch_tare": "Tare",
    "btn_touch_tare_all": "Tare All Touch Modules",
    "touch_value_mode": "Touch Value Mode:",
    "pressure_array_touch_value_mode": "Pressure Array Touch Value Mode:",
    "btn_touch_tare_cancel": "Cancel Tare",
    "btn_tare": "Tare",
    "btn_touch_zero_calibrate": "Tare",
    "btn_touch_zero_cancel": "Cancel Tare",
    "finger_selection": "Finger Selection",
    "touch_data": "Touch Data",
    "pressure_array_touch": "pressure_array_* Touch",
    "tangential_force": "Tangential Force",
    "proximity": "Proximity",
    "status": "Status",

    # Touch sensor confirmation dialogs
    "dialog_calibrate_title": "Confirm Calibration",
    "dialog_calibrate_message": (
        "Are you sure you want to calibrate the touch sensors?\n\n"
        "Purpose: Recalibrates the touch sensor baseline values to improve accuracy.\n\n"
        "Effects:\n"
        "• Resets the zero-point reference for force measurements\n"
        "• Should be performed when sensors show drift or inaccurate readings\n"
        "• Fingers should be in a relaxed, unloaded state during calibration\n\n"
        "This operation takes a few seconds to complete."
    ),
    "dialog_reset_title": "Confirm Reset",
    "dialog_reset_message": (
        "Are you sure you want to reset the touch sensors?\n\n"
        "Purpose: Resets touch sensors to their default factory state.\n\n"
        "Effects:\n"
        "• Clears all calibration data\n"
        "• Restores default sensor parameters\n"
        "• May require re-calibration after reset\n\n"
        "This operation cannot be undone."
    ),

    # Data collection panel
    "data_collection": "Data Collection",
    "collection_settings": "Collection Settings",
    "frequency_hz": "Frequency (Hz)",
    "duration_sec": "Duration (sec)",
    "save_path": "Save Path",
    "data_types": "Data Types",
    "motor_status": "Motor Status",
    "touch_read_mode": "Touch Read Mode",
    "touch_layout": "Touch Layout:",
    "btn_start_collection": "Start Collection",
    "btn_stop_collection": "Stop Collection",
    "collection_status": "Collection Status",
    "status_not_started": "Not started",
    "status_collecting": "Collecting",
    "status_completed": "Completed",
    "log_start_collection": "Starting collection...",
    "log_stop_collection": "Collection stopped",
    "log_save_to": "Saving to: {path}",
    "log_collection_done": "Collection completed, {count} records",
    "log_collection_failed": "Collection failed: {error}",
    "log": "Log",

    # System config panel
    "system_config": "System Config",
    "system_overview": "Overview",
    "motor_health_summary": "Motor Health",
    "show_motor_details": "Show 21-motor details",
    "motor_online_summary": "Online: {count}/21",
    "motor_online_summary_unavailable": "Online: --/21",
    "motor_max_temp_summary": "Max temperature: {value} °C",
    "motor_fault_summary": "Faults: {count}",
    "motor_fault_summary_unavailable": "Faults: --",
    "touch_firmware_unavailable": "{families}: version reading unsupported",
    "device_info": "Device Info",
    "serial_number": "Serial Number",
    "firmware_version": "Firmware Version",
    "model": "Product Model",
    "slave_id_settings": "Slave ID Settings",
    "new_slave_id": "New Slave ID",
    "system_control": "System Control",
    "btn_reboot": "Reboot Device",
    "btn_factory_reset": "Factory Reset",
    "operation_log": "Operation Log",
    "confirm": "Confirm",
    "confirm_factory_reset": "Are you sure you want to factory reset? This cannot be undone!",
    "confirm_reboot": "Are you sure you want to reboot the device?\n\nThis will temporarily disconnect the current connection.",
    "reboot_info_msg": "The device is rebooting.\n\nThe system will automatically attempt to reconnect once it is ready.",
    "log_setting_slave_id": "Setting slave ID to {id}...",
    "log_slave_id_set": "Slave ID set to {id}",
    "log_slave_id_failed": "Failed to set slave ID: {error}",
    "log_rebooting": "Rebooting device...",
    "log_rebooted": "Device rebooted",
    "log_reboot_failed": "Reboot failed: {error}",
    "log_factory_resetting": "Factory resetting...",
    "log_factory_reset_done": "Factory reset completed",
    "log_factory_reset_failed": "Factory reset failed: {error}",

    # Action sequence panel
    "action_sequence": "Action Sequence",
    "preset_actions": "Preset Actions",
    "preset": "Preset",
    "btn_load": "Load",
    "action_list": "Action List",
    "action_index": "Index",
    "action_duration": "Duration (ms)",
    "action_mode": "Mode",
    "action_positions": "Positions",
    "action_durations": "Durations",
    "btn_add": "Add",
    "btn_remove": "Remove",
    "btn_clear": "Clear",
    "execute_control": "Execute Control",
    "custom_slot": "Custom Slot",
    "btn_upload": "Upload",
    "btn_run": "Run",
    "btn_stop": "Stop",
    "file_operations": "File Operations",
    "btn_import": "Import",
    "btn_export": "Export",
    "success": "Success",
    "error": "Error",
    "upload_success": "Action sequence uploaded successfully",
    "upload_failed": "Upload failed",
    "run_failed": "Run failed",
    "import_failed": "Import failed",
    "export_failed": "Export failed",

    # Realtime monitor panel
    "realtime_monitor": "Realtime Monitor",
    "config": "Config",
    "time_window": "Time Window",
    "update_rate": "Update Rate",
    "control": "Control",
    "statistics": "Statistics",
    "frequency": "Frequency",
    "latency": "Latency",
    "packets": "Packets",
    "errors": "Errors",
    "speed": "Velocity",
    "touch_force": "Touch Force",

    # Timing test panel
    "timing_test": "Timing Test",
    "test_config": "Test Configuration",
    "test_mode": "Test Mode",
    "mode_all_fingers": "All Fingers",
    "mode_single_finger": "Single Finger",
    "finger_label": "Finger:",
    "num_cycles": "Number of Cycles",
    "timeout_sec": "Timeout (sec)",
    "read_freq": "Read Freq",
    "chart_freq": "Chart Freq",
    "avg_latency": "Avg Latency",
    "no_chart_available": "pyqtgraph not installed - no chart available",
    "btn_start_test": "Start Test",
    "btn_stop_test": "Stop Test",
    "test_results": "Test Results",
    "position": "Position",
    "time_sec": "Time (s)",
    "position_tracking": "Position Tracking",
    "test_starting": "Starting test...",
    "moving_to_initial": "Moving to initial position...",
    "cycle": "Cycle",
    "testing_close": "Testing close...",
    "testing_open": "Testing open...",
    "close_time": "Close time",
    "open_time": "Open time",
    "test_summary": "Test Summary",
    "avg_close_time": "Avg close time",
    "avg_open_time": "Avg open time",
    "min_close_time": "Min close time",
    "max_close_time": "Max close time",
    "min_open_time": "Min open time",
    "max_open_time": "Max open time",
    "test_completed": "Test completed",
    "test_failed": "Test failed",

    # DFU panel
    "dfu_upgrade": "DFU Upgrade",
    "dfu_warning_title": "⚠ Firmware Upgrade Notice",
    "dfu_warning_1": "1. Do not disconnect power or USB cable during upgrade",
    "dfu_warning_2": "2. Do not operate the device during upgrade",
    "dfu_warning_3": "3. Device will automatically restart after upgrade",
    "device_type": "Device Type",
    "current_firmware": "Current Firmware",
    "firmware_type": "Firmware Type",
    "firmware_file": "Firmware File",
    "btn_browse": "Browse...",
    "dfu_status_waiting": "Waiting to start",
    "dfu_status_idle": "Status: Idle",
    "btn_start_upgrade": "🚀 Start Upgrade",
    "btn_reset_state": "🔄 Reset State",
    "dfu_reset_tooltip": "Click to reset if DFU shows 'dfu is not available'",
    "dfu_progress": "Upgrade Progress",
    "dfu_select_file": "Please select firmware file",
    "dfu_starting": "Starting upgrade...",
    "dfu_completed": "Upgrade completed",
    "dfu_failed": "Upgrade failed",
    "note_modbus_ota_requires_0_0_4": "Note: Modbus OTA is only supported on firmware version >= 0.0.4. Older versions must use CANFD.",

    # DFU state strings
    "dfu_state_idle": "Idle",
    "dfu_state_starting": "Starting",
    "dfu_state_started": "Started",
    "dfu_state_transferring": "Transferring",
    "dfu_state_completed": "Completed",
    "dfu_state_aborted": "Aborted",
    "dfu_success_reboot": "Firmware upgrade successful! Device will restart.",
    "dfu_aborted": "Firmware upgrade aborted",
    "dfu_timeout": "Upgrade timeout, state: {state}",
    "dfu_fail_msg": "Upgrade failed: {error}",
    "device_type_none": "Device Type: --",
    "current_firmware_none": "Current FW: --",
    "select_firmware_file_title": "Select Firmware File",
    "error_no_device": "Please connect a device first",
    "error_invalid_file": "Please select a valid firmware file",
    "dfu_confirm_title": "Confirm Upgrade",
    "dfu_confirm_msg": "Are you sure you want to start the firmware upgrade?\n\nDo NOT disconnect or power off during the upgrade.",
    "dfu_upgrading": "Upgrading...",
    "dfu_state_prefix": "State: ",
    "dfu_upgrading_progress": "Upgrading... {percent}%",
    "dfu_state_unknown": "Unknown({state})",
    "dfu_success_short": "✅ Upgrade successful, device restarting",
    "dfu_failed_short": "❌ Upgrade failed",
    "dfu_reset_success_title": "Success",
    "dfu_reset_success_msg": "DFU state reset, ready to start over.",
    "dfu_reset_fail_msg": "Reset failed: {error}",
    "dfu_state_reset": "State reset successfully",

    "dfu_overlay_warning": "⚠ Firmware upgrading, do not operate...",
    "dfu_status_warning": "⚠ DFU upgrading, do not disconnect...",
    "dfu_wait_reconnect": "DFU completed - Waiting for device to restart and reconnect...",
    "status_connection_lost": "⚠ Connection lost - device might be disconnected",
    "status_reconnecting": "Reconnecting to device...",
    "motor_data": "Motor Data",
    "select_directory": "Select Directory",
    "warning": "Warning",

    # Action Sequence Panel
    "action_fist": "Fist",
    "action_open": "Open",
    "action_pinch_two": "Pinch Two",
    "action_pinch_three": "Pinch Three",
    "action_pinch_side": "Pinch Side",
    "action_point": "Point",
    "action_wave": "Wave",

    # Motor settings
    "turbo_mode": "Turbo Mode",
    "enable_turbo": "Enable Turbo Mode",
    "turbo_interval": "Interval (ms)",
    "turbo_duration": "Duration (ms)",
    "position_calibration": "Position Calibration",
    "auto_calibration": "Power-on Auto Calibration",
    "manual_calibration": "Manual Calibration",
    "force_level": "Force Level",
    "force_small": "Small",
    "force_normal": "Normal",
    "force_full": "Full",
    "unit_normalized": "Normalized (0-1000)",
    "unit_physical": "Physical (degrees/mA)",
    "peripheral_settings": "Peripheral Settings",
    "led": "LED",
    "buzzer": "Buzzer",
    "vibration": "Vibration",
    "refresh_settings": "Refresh Settings",

    # Communication settings
    "modbus_baudrate": "RS485 Baudrate",
    "canfd_baudrate": "CANFD Baudrate",
    "current_settings": "Current Settings",
    "confirm_baudrate_change": "Confirm Baudrate Change",
    "device_will_reboot": "Device will reboot after change.",

    # Finger settings
    "finger_settings": "Finger Settings",
    "protected_currents": "Protect Currents",
    "min_position": "Min Position",
    "max_position": "Max Position",
    "max_speed": "Max Velocity",
    "max_current": "Max Current",
    "protected_current": "Protect Current",
    "apply": "Apply",
    "apply_all": "Apply All",
    "finger_thumb_base": "Thumb Base",
    "finger_thumb_aux": "Thumb Aux",

    # Revo3 Motor Settings
    "revo3_runtime": "Runtime",
    "runtime_flags": "Runtime Flags",
    "protection": "Safety Protection",
    "refresh_status_info": "Refresh Status & Info",
    "settings": "⚙ Settings",

    "joint_protect_current": "Joint Protection Current",
    "joint_protect_sdk_required": "This GUI and the loaded SDK do not match. Joint protection current cannot be read. Use the matching SDK to enable this setting.",
    "parameter_refresh_failed": "Could not read parameters. Refresh to retry; editing is disabled until valid values are available.",
    "position_limits": "Joint Position Limits",
    "speed_limits": "Joint Speed Limits",
    "global_settings": "Global Settings",
    "auto_refresh": "Auto Refresh (3s)",
    "read_parameters": "Read Parameters",
    "btn_apply": "Apply",
    "btn_set": "Set",
    "joint_pos_limits": "Joint Position Limits (°)",
    "product_joint_range": "Product motion range: {minimum}° to {maximum}°",
    "position_limit_readback": "Device-reported position limits: {minimum:.2f}° to {maximum:.2f}°",
    "position_limits_loading": "Reading device position limits. Position, trajectory, and MIT controls are disabled.",
    "position_limits_unavailable": "Valid 21-joint limits are unavailable. Position, trajectory, and MIT controls are disabled.",
    "retry_position_limits": "Read Position Limits",
    "position_limits_read_only": "Joint position limits are read-only.",
    "position_target_rejected": "Command blocked: J{joint} target {target:.2f}° is outside [{minimum:.2f}°, {maximum:.2f}°].",
    "joint_speed_limits": "Joint Speed Limits (rpm)",
    "calibration_current": "Calibration Current (mA)",
    "max_continuous_current": "Max Continuous Current (mA)",
    "auto_clear_motor_faults": "Auto Clear Motor Faults",
    "btn_manual_calibration": "🔧 Manual Calibration",
    "clear_faults": "🗑 Clear Motor Faults",
    "btn_open": "Open",
    "btn_close": "Close",
    "btn_run_finger": "▶ Run Finger",
    "hw": "Hardware Revision",
    "fw": "Firmware Version",
    "sn": "Serial Number",
    "sku": "SKU",
    "touch_layout_label": "Touch Layout",
    "online": "Online Nodes",
    "offline": "Offline Nodes",
    "temp": "Drive-board Temp",
    "error_nodes": "Error Nodes",
    "max_temp": "Max Temp",
    "overheat": "Overtemperature protection",
    "drive_temperature": "Drive-board temperature",
    "drive_temperature_tooltip": "Internal drive-board temperature. The firmware protection threshold is 105°C; this is not a recommended continuous operating temperature. Protection status follows firmware fault feedback.",
    "warm": "Warm",
    "no_errors": "No Errors",

    # Modes
    "mode_impedance": "Impedance",
    "mode_damping": "Damping",
    "mode_mit": "MIT",
    "mode_trajectory": "Trajectory",
    "communication": "Communication Settings",
    "revo3_status": "Status",

    "system_state": "System State",
    "error_code": "Error Code",
    "current_ma": "Current (mA)",
    "voltage_v": "Voltage (V)",
    "power_w": "Power (W)",
    "temperature_c": "Temperature (°C)",
    "motor_info": "Motor Info",
    "motor_id": "Motor ID",
    "motor": "Motor",

    "timing_step": "Step",

    # Touch Sensor Panel
    "touch_summary": "Summary",
    "touch_palm": "Palm",
    "touch_thumb": "Thumb",
    "touch_index": "Index",
    "touch_middle": "Middle",
    "touch_ring": "Ring",
    "touch_pinky": "Pinky",

    # Timing Test
    "timing_control": "Control",
    "timing_signal": "Signal",
    "timing_sine": "Sine",
    "timing_square": "Square",
    "timing_triangle": "Triangle",

    # System Config
    "config_modbus": "Modbus/RS485",
    "config_revo3_status": "Status",

    "reset_finger_defaults": "↩ Reset Finger Defaults",
    "touch_screen": "Touch Screen",
    "btn_teaching_mode": "🎓 Teaching Mode",
    "software_e_stop": "🛑 Software Stop",
    "use_broadcast_id": "Use Broadcast ID",
    "motor_fault_log": "Motor Fault Log",
    "diagnostics": "📊 Hardware Diagnostics",
    "diag_read": "Read Info",
    "motor_status_info": "Motor Status Info",

    # Teaching panel
    "teaching_mode": "Teaching Mode",
    "teaching_controls": "Controls",
    "teaching_record": "Record",
    "teaching_stop": "Stop",
    "teaching_play": "Playback",
    "teaching_save": "Save",
    "teaching_load": "Load",
    "teaching_save_title": "Save Trajectory",
    "teaching_load_title": "Load Trajectory",
    "teaching_record_freq": "Record Freq:",
    "teaching_playback_speed": "Speed:",
    "teaching_loop_count": "Loops:",
    "teaching_status": "Status",
    "teaching_state_idle": "Idle",
    "teaching_state_recording": "Recording...",
    "teaching_state_playing": "Playing...",
    "teaching_trajectory_info": "Trajectory Info",

    # Collision Protection
    "collision_protection": "Collision Protection",
    "collision_src_hybrid": "Hybrid",
    "collision_src_hardware": "Hardware Only",
    "collision_src_software": "Software Only",
    "collision_strat_softstop": "Soft Stop",
    "collision_strat_zeroforce": "Zero Force",
    "collision_strat_holdactual": "Hold Position",
    "collision_err_deg": "Position Error (°):",
    "collision_cur_ma": "Current (mA):",
    "collision_debounce": "Debounce (ms):",
    "collision_cache": "Cache (ms):",
    "collision_auto_clear": "Auto Clear (ms):",
    "btn_apply": "Apply",
    "btn_reset_collision": "Reset Collision",
    "collision_status_prefix": "Collision Status",
    "collision_status_enabled": "enabled",
    "collision_status_disabled": "disabled",
    "collision_status_unsupported": "unsupported",
    "collision_status_sdk_unsupported": "SDK unsupported",
    "collision_status_active": "Collision Active",
    "vision_touch_tab": "VisionTouch",
    "vision_touch_sensor": "VisionTouch Sensor",
    "vision_tactile_overview": "Overview",
    "vision_tactile_depth_map": "Depth Map",
    "vision_tactile_3d_view": "3D View",
    "vision_tactile_marker": "Marker",
    "vision_tactile_images": "Images",
    "vision_tactile_slip_detection": "Slip Detection",

    # FPS
    "fps_motor_prefix": "State Reads",
    "fps_touch_prefix": "Touch Reads",
    "fps_ui_prefix": "GUI Update Rate",
    "fps_read_tooltip": (
        "Completed reads in the last 1 second; the first second fills the window. "
        "State reads include positions, velocities, currents, and operating states. "
        "GUI updates count dispatches, not rendered frames. "
        "These are not bus frame rates or firmware sample rates."
    ),
    "touch_latency_timer_hint": (
        "Touch sampling is {actual:.1f} Hz (target {target:.0f} Hz) on FTDI port "
        "{port}. Check Windows Device Manager > Ports > Port Settings > Advanced > "
        "Latency Timer (1 ms). Other transport or device limits may also reduce the rate."
    ),
}


# Chinese translations aligned with SDK 2.x public API & models
TRANSLATIONS_ZH = {
    "export_diagnostics": "导出诊断包...",
    "diagnostics_failed": "无法保存诊断 ZIP，请检查保存目录和应用日志。",
    "diagnostics_saved": "诊断包已保存：",
    "diagnostics_replace": "文件已存在，是否替换？\n{path}",
    "diagnostics_wait": "请等待诊断导出完成后再关闭窗口。",
    # Main window
    "app_title": "BC Revo3 SDK 控制台",
    "menu_file": "文件",
    "menu_help": "帮助",
    "menu_exit": "退出",
    "menu_about": "关于",
    "menu_language": "语言",
    "lang_english": "English",
    "lang_chinese": "中文",
    "status_disconnected": "未连接",
    "status_connected": "已连接",
    "ready": "就绪",

    # About Dialog
    "about_title": "关于 BC Revo3 SDK GUI",
    "about_text": (
        "BC Revo3 SDK 图形界面工具\n\n"
        "支持协议:\n"
        "- Modbus/RS485\n"
        "- CANFD\n\n"
        "支持设备:\n"
        "- Revo3 Basic / Revo3 Basic Touch\n"
        "- Revo3 Pro / Revo3 Pro Touch\n"
        "- Revo3 Ultra / Revo3 Ultra Touch / Revo3 Ultra VisionTouch\n\n"
        "© 2026 BrainCo"
    ),

    # Connection Panel
    "connection_settings": "连接设置",
    "connection_info": "连接信息",
    "protocol": "通信协议",
    "modbus_params": "RS485 参数",
    "serial_port": "串口端口",
    "port": "端口",
    "baudrate": "波特率",
    "baud": "波特率",
    "slave_id": "从机 ID",
    "id": "ID",
    "can_params": "CANFD 参数",
    "adapter": "适配器",
    "channel": "通道",
    "btn_connect": "连接",
    "btn_disconnect": "断开连接",
    "btn_auto_detect": "🔍 自动检测",
    "status_connecting": "连接中...",
    "status_connect_failed": "连接失败",
    "error_sdk_not_installed": "错误: bc_revo3_sdk 未安装",
    "error_not_implemented": "错误: {protocol} 尚未实现",

    # Motor Control Panel
    "motor_control": "电机控制",
    "motor_config": "关节参数配置",
    "control_mode": "控制模式",
    "mode": "模式",
    "mode_position": "位置控制",
    "mode_speed": "速度控制",
    "or_speed": "或速度 (rpm)",
    "speed_priority_tooltip": "如果大于 0，则优先使用速度规划（覆盖时间周期）",
    "mode_current": "电流控制",
    "mode_torque": "力矩控制",
    "finger_control": "手指控制",
    "finger_thumb": "拇指",
    "finger_index": "食指",
    "finger_middle": "中指",
    "finger_ring": "无名指",
    "finger_pinky": "小指",
    "current": "电流",
    "global_control": "全局控制",
    "btn_open_all": "全部张开",
    "btn_close_all": "全部闭合",
    "btn_stop_all": "全部停止",
    "btn_zero_all": "全部归零",

    # Touch Sensor Panel
    "touch_sensor": "触觉传感器",
    "touch_control": "触觉控制",
    "btn_enable_touch": "启用触觉",
    "btn_calibrate": "校准",
    "btn_reset": "复位",
    "btn_read_touch_enabled": "读取使能状态",
    "btn_read_touch_snapshot": "读取快照",
    "btn_enable_all_touch": "全部启用",
    "btn_disable_all_touch": "全部停用",
    "btn_read_module_sns": "读取SN",
    "btn_read_point_counts": "读取点数",
    "btn_read_mode": "读取数值模式",
    "btn_read_pressure_array_mode": "读取 Pressure Array 数值模式",
    "btn_read_tare_status": "读取清零状态",
    "btn_touch_tare": "清零",
    "btn_touch_tare_all": "全部触觉清零",
    "touch_value_mode": "触觉数值模式：",
    "pressure_array_touch_value_mode": "Pressure Array 触觉数值模式：",
    "btn_touch_tare_cancel": "取消清零",
    "btn_tare": "清零",
    "btn_touch_zero_calibrate": "清零",
    "btn_touch_zero_cancel": "取消清零",
    "finger_selection": "手指选择",
    "touch_data": "触觉数据",
    "pressure_array_touch": "pressure_array_* 触觉",
    "tangential_force": "切向力",
    "proximity": "接近值",
    "status": "状态",

    # Touch Sensor Confirmation Dialogs
    "dialog_calibrate_title": "确认校准",
    "dialog_calibrate_message": (
        "确定要校准触觉传感器吗？\n\n"
        "用途：重新校准触觉传感器的基准值，以提高测量精度。\n\n"
        "影响：\n"
        "• 重置力测量的零点参考值\n"
        "• 当传感器出现漂移或读数不准确时应执行此操作\n"
        "• 校准期间手指应处于放松、无负载状态\n\n"
        "此操作需要几秒钟完成。"
    ),
    "dialog_reset_title": "确认复位",
    "dialog_reset_message": (
        "确定要复位触觉传感器吗？\n\n"
        "用途：将触觉传感器恢复到默认出厂状态。\n\n"
        "影响：\n"
        "• 清除所有校准数据\n"
        "• 恢复默认传感器参数\n"
        "• 复位后可能需要重新校准\n\n"
        "此操作无法撤销。"
    ),

    # Data Collection Panel
    "data_collection": "数据采集",
    "collection_settings": "采集设置",
    "frequency_hz": "采集频率 (Hz)",
    "duration_sec": "采集时长 (秒)",
    "save_path": "保存路径",
    "data_types": "数据类型",
    "motor_status": "电机状态",
    "touch_read_mode": "触觉读取模式",
    "touch_layout": "触觉布局:",
    "btn_start_collection": "开始采集",
    "btn_stop_collection": "停止采集",
    "collection_status": "采集状态",
    "status_not_started": "未开始",
    "status_collecting": "采集中",
    "status_completed": "已完成",
    "log_start_collection": "开始采集...",
    "log_stop_collection": "停止采集",
    "log_save_to": "保存到: {path}",
    "log_collection_done": "采集完成，共 {count} 条数据",
    "log_collection_failed": "采集失败: {error}",
    "log": "日志",

    # System Config Panel
    "system_config": "系统配置",
    "system_overview": "概览",
    "motor_health_summary": "电机健康摘要",
    "show_motor_details": "显示 21 路电机明细",
    "motor_online_summary": "在线：{count}/21",
    "motor_online_summary_unavailable": "在线：--/21",
    "motor_max_temp_summary": "最高温度：{value} °C",
    "motor_fault_summary": "故障：{count}",
    "motor_fault_summary_unavailable": "故障：--",
    "touch_firmware_unavailable": "{families}：不支持版本读取",
    "device_info": "设备信息",
    "serial_number": "设备序列号",
    "firmware_version": "固件版本",
    "model": "产品型号",
    "slave_id_settings": "从机ID设置",
    "new_slave_id": "新从机ID",
    "system_control": "系统控制",
    "btn_reboot": "重启设备",
    "btn_factory_reset": "恢复出厂设置",
    "operation_log": "操作日志",
    "confirm": "确认",
    "confirm_factory_reset": "确定要恢复出厂设置吗？此操作不可撤销！",
    "confirm_reboot": "确定要重启设备吗？\n\n这将暂时断开当前的连接。",
    "reboot_info_msg": "设备正在重启。\n\n系统将在设备就绪后自动尝试重新连接。",
    "log_setting_slave_id": "设置从机ID为 {id}...",
    "log_slave_id_set": "从机ID已设置为 {id}",
    "log_slave_id_failed": "设置从机ID失败: {error}",
    "log_rebooting": "重启设备...",
    "log_rebooted": "设备已重启",
    "log_reboot_failed": "重启失败: {error}",
    "log_factory_resetting": "恢复出厂设置...",
    "log_factory_reset_done": "已恢复出厂设置",
    "log_factory_reset_failed": "恢复出厂设置失败: {error}",

    # Action Sequence Panel
    "action_sequence": "动作序列",
    "preset_actions": "预设动作",
    "preset": "预设",
    "btn_load": "加载",
    "action_list": "动作列表",
    "action_index": "序号",
    "action_duration": "时长 (ms)",
    "action_mode": "模式",
    "action_positions": "位置",
    "action_durations": "时长",
    "btn_add": "添加",
    "btn_remove": "移除",
    "btn_clear": "清空",
    "execute_control": "执行控制",
    "custom_slot": "自定义槽位",
    "btn_upload": "上传",
    "btn_run": "运行",
    "btn_stop": "停止",
    "file_operations": "文件操作",
    "btn_import": "导入",
    "btn_export": "导出",
    "success": "成功",
    "error": "错误",
    "upload_success": "动作序列上传成功",
    "upload_failed": "上传失败",
    "run_failed": "运行失败",
    "import_failed": "导入失败",
    "export_failed": "导出失败",

    # Realtime Monitor Panel
    "realtime_monitor": "实时监控",
    "config": "配置",
    "time_window": "时间窗口",
    "update_rate": "更新频率",
    "control": "控制",
    "statistics": "统计信息",
    "frequency": "采样频率",
    "latency": "通信延迟",
    "packets": "数据包数",
    "errors": "错误计数",
    "speed": "角速度",
    "touch_force": "触觉受力",

    # Timing Test Panel
    "timing_test": "时序测试",
    "test_config": "测试配置",
    "test_mode": "测试模式",
    "mode_all_fingers": "所有手指",
    "mode_single_finger": "单指测试",
    "finger_label": "手指:",
    "num_cycles": "循环次数",
    "timeout_sec": "超时时间 (秒)",
    "read_freq": "读取频率",
    "chart_freq": "图表刷新率",
    "avg_latency": "平均延迟",
    "no_chart_available": "未安装 pyqtgraph - 无法显示图表",
    "btn_start_test": "开始测试",
    "btn_stop_test": "停止测试",
    "test_results": "测试结果",
    "position": "位置",
    "time_sec": "时间 (秒)",
    "position_tracking": "位置追踪",
    "test_starting": "开始测试...",
    "moving_to_initial": "移动到初始位置...",
    "cycle": "循环",
    "testing_close": "测试闭合...",
    "testing_open": "测试张开...",
    "close_time": "闭合时间",
    "open_time": "张开时间",
    "test_summary": "测试总结",
    "avg_close_time": "平均闭合时间",
    "avg_open_time": "平均张开时间",
    "min_close_time": "最小闭合时间",
    "max_close_time": "最大闭合时间",
    "min_open_time": "最小张开时间",
    "max_open_time": "最大张开时间",
    "test_completed": "测试完成",
    "test_failed": "测试失败",

    # DFU Panel
    "dfu_upgrade": "固件升级 (DFU)",
    "dfu_warning_title": "⚠ 固件升级注意事项",
    "dfu_warning_1": "1. 升级过程中请勿断开电源或通信线缆",
    "dfu_warning_2": "2. 升级过程中请勿操作设备",
    "dfu_warning_3": "3. 升级完成后设备将自动重启",
    "device_type": "设备类型",
    "current_firmware": "当前固件",
    "firmware_type": "固件目标",
    "firmware_file": "固件文件",
    "btn_browse": "浏览...",
    "dfu_status_waiting": "等待开始",
    "dfu_status_idle": "状态: 空闲",
    "btn_start_upgrade": "🚀 开始升级",
    "btn_reset_state": "🔄 重置状态",
    "dfu_reset_tooltip": "如果 DFU 状态异常，点击此按钮重置状态",
    "dfu_progress": "升级进度",
    "dfu_select_file": "请选择固件文件",
    "dfu_starting": "开始升级...",
    "dfu_completed": "升级完成",
    "dfu_failed": "升级失败",
    "note_modbus_ota_requires_0_0_4": "注意: Modbus OTA 仅支持 >= 0.0.4 版本的固件。老版本必须使用 CANFD 进行升级。",

    # DFU state strings
    "dfu_state_idle": "空闲",
    "dfu_state_starting": "启动中",
    "dfu_state_started": "已启动",
    "dfu_state_transferring": "传输中",
    "dfu_state_completed": "已完成",
    "dfu_state_aborted": "已中止",
    "dfu_success_reboot": "固件升级成功！设备将自动重启。",
    "dfu_aborted": "固件升级被中止",
    "dfu_timeout": "升级超时，状态: {state}",
    "dfu_fail_msg": "升级失败: {error}",
    "device_type_none": "设备类型: --",
    "current_firmware_none": "当前固件: --",
    "select_firmware_file_title": "选择固件文件",
    "error_no_device": "请先连接设备",
    "error_invalid_file": "请选择有效的固件文件",
    "dfu_confirm_title": "确认升级",
    "dfu_confirm_msg": "确定要开始固件升级吗？\n\n升级过程中请勿断开连接或关闭电源。",
    "dfu_upgrading": "正在升级...",
    "dfu_state_prefix": "状态: ",
    "dfu_upgrading_progress": "正在升级... {percent}%",
    "dfu_state_unknown": "未知({state})",
    "dfu_success_short": "✅ 升级成功，设备将自动重启",
    "dfu_failed_short": "❌ 升级失败",
    "dfu_reset_success_title": "成功",
    "dfu_reset_success_msg": "DFU 状态已重置，可以重新开始升级",
    "dfu_reset_fail_msg": "重置失败: {error}",
    "dfu_state_reset": "状态已重置",

    "dfu_overlay_warning": "⚠ 固件升级中，请勿操作...",
    "dfu_status_warning": "⚠ DFU 升级中，请勿断开连接...",
    "dfu_wait_reconnect": "DFU 完成 - 等待设备重启后自动重连...",
    "status_connection_lost": "⚠ 连接丢失 - 设备可能已断开",
    "status_reconnecting": "正在重新连接设备...",
    "motor_data": "电机数据",
    "select_directory": "选择目录",
    "warning": "警告",

    # Action Sequence Panel
    "action_fist": "握拳",
    "action_open": "张开",
    "action_pinch_two": "两指捏",
    "action_pinch_three": "三指捏",
    "action_pinch_side": "侧捏",
    "action_point": "指向",
    "action_wave": "波浪",

    # Motor settings
    "turbo_mode": "Turbo模式",
    "enable_turbo": "启用Turbo模式",
    "turbo_interval": "间隔 (ms)",
    "turbo_duration": "持续时间 (ms)",
    "position_calibration": "位置校准",
    "auto_calibration": "开机自动校准",
    "manual_calibration": "手动校准",
    "force_level": "力度等级",
    "force_small": "小",
    "force_normal": "中",
    "force_full": "大",
    "unit_normalized": "归一化 (0-1000)",
    "unit_physical": "物理单位 (度/mA)",
    "peripheral_settings": "外设设置",
    "led": "LED",
    "buzzer": "蜂鸣器",
    "vibration": "振动",
    "refresh_settings": "刷新设置",

    # Communication settings
    "modbus_baudrate": "RS485 波特率",
    "canfd_baudrate": "CANFD 波特率",
    "current_settings": "当前设置",
    "confirm_baudrate_change": "确认波特率更改",
    "device_will_reboot": "更改后设备将重启。",

    # Finger settings
    "finger_settings": "手指设置",
    "protected_currents": "保护电流",
    "min_position": "最小位置",
    "max_position": "最大位置",
    "max_speed": "最大速度",
    "max_current": "最大电流",
    "protected_current": "保护电流",
    "apply": "应用",
    "apply_all": "全部应用",
    "finger_thumb_base": "拇指根部",
    "finger_thumb_aux": "拇指辅助",

    # Revo3 Motor Settings
    "revo3_runtime": "运行参数",
    "runtime_flags": "运行参数标识",
    "protection": "安全保护",
    "refresh_status_info": "刷新状态与信息",
    "settings": "⚙ 设置",

    "joint_protect_current": "关节保护电流",
    "joint_protect_sdk_required": "GUI 与已加载的 SDK 不匹配，无法读取逐关节保护电流。请使用配套 SDK 后重试。",
    "parameter_refresh_failed": "参数读取失败，请刷新重试；读到有效参数前暂停编辑。",
    "position_limits": "关节位置限制",
    "speed_limits": "关节速度限制",
    "global_settings": "全局设置",
    "auto_refresh": "自动刷新 (3s)",
    "read_parameters": "读取参数",
    "btn_apply": "应用",
    "btn_set": "设置",
    "joint_pos_limits": "关节位置限制 (°)",
    "product_joint_range": "产品规格角度范围：{minimum}° 至 {maximum}°",
    "position_limit_readback": "设备回读位置限位：{minimum:.2f}° 至 {maximum:.2f}°",
    "position_limits_loading": "正在读取设备位置限位。位置、轨迹和 MIT 控制暂不可用。",
    "position_limits_unavailable": "未读取到有效的 21 轴位置限位。位置、轨迹和 MIT 控制不可用。",
    "retry_position_limits": "读取位置限位",
    "position_limits_read_only": "关节位置限位为只读。",
    "position_target_rejected": "指令已拦截：J{joint} 目标 {target:.2f}° 超出设备限位 [{minimum:.2f}°, {maximum:.2f}°]。",
    "joint_speed_limits": "关节速度限制 (rpm)",
    "calibration_current": "校准电流 (mA)",
    "max_continuous_current": "最大持续电流 (mA)",
    "auto_clear_motor_faults": "自动清除电机故障",
    "btn_manual_calibration": "🔧 手动校准",
    "clear_faults": "🗑 清除电机故障",
    "btn_open": "张开",
    "btn_close": "闭合",
    "btn_run_finger": "▶ 运行手指",
    "hw": "硬件版本",
    "fw": "固件版本",
    "sn": "设备序列号",
    "sku": "SKU",
    "touch_layout_label": "触觉布局",
    "online": "在线节点",
    "offline": "离线节点",
    "temp": "驱动板温度",
    "error_nodes": "故障节点",
    "max_temp": "最高温度",
    "overheat": "过温保护",
    "drive_temperature": "驱动板温度",
    "drive_temperature_tooltip": "驱动板内部温度。固件过温保护阈值为 105℃，该值不是建议持续工作温度。保护状态以固件故障反馈为准。",
    "warm": "偏高",
    "no_errors": "无错误",

    # Modes
    "mode_impedance": "阻抗模式",
    "mode_damping": "阻尼模式",
    "mode_mit": "MIT 阻抗",
    "mode_trajectory": "轨迹规划",
    "communication": "通信设置",
    "revo3_status": "状态",

    "system_state": "系统状态",
    "error_code": "错误码",
    "current_ma": "电流 (mA)",
    "voltage_v": "电压 (V)",
    "power_w": "功率 (W)",
    "temperature_c": "温度 (°C)",
    "motor_info": "电机信息",
    "motor_id": "电机 ID",
    "motor": "电机",

    "timing_step": "阶跃",

    # Touch Sensor Panel
    "touch_summary": "总览",
    "touch_palm": "手掌",
    "touch_thumb": "拇指",
    "touch_index": "食指",
    "touch_middle": "中指",
    "touch_ring": "无名指",
    "touch_pinky": "小指",

    # Timing Test
    "timing_control": "控制",
    "timing_signal": "信号",
    "timing_sine": "正弦波",
    "timing_square": "方波",
    "timing_triangle": "三角波",

    # System Config
    "config_modbus": "Modbus/RS485",
    "config_revo3_status": "状态",

    "reset_finger_defaults": "↩ 恢复手指默认参数",
    "touch_screen": "触屏功能",
    "btn_teaching_mode": "🎓 示教模式",
    "software_e_stop": "🛑 软件停止",
    "use_broadcast_id": "使用广播ID",
    "motor_fault_log": "电机故障日志",
    "diagnostics": "📊 硬件诊断",
    "diag_read": "读取信息",
    "motor_status_info": "电机状态信息",

    # Teaching panel
    "teaching_mode": "示教模式",
    "teaching_controls": "控制",
    "teaching_record": "录制",
    "teaching_stop": "停止",
    "teaching_play": "回放",
    "teaching_save": "保存",
    "teaching_load": "加载",
    "teaching_save_title": "保存轨迹",
    "teaching_load_title": "加载轨迹",
    "teaching_record_freq": "录制频率:",
    "teaching_playback_speed": "速度:",
    "teaching_loop_count": "循环:",
    "teaching_status": "状态",
    "teaching_state_idle": "空闲",
    "teaching_state_recording": "录制中...",
    "teaching_state_playing": "回放中...",
    "teaching_trajectory_info": "轨迹信息",

    # Collision Protection
    "collision_protection": "碰撞保护",
    "collision_src_hybrid": "混合检测 (Hybrid)",
    "collision_src_hardware": "仅硬件检测 (HardwareOnly)",
    "collision_src_software": "仅软件检测 (SoftwareOnly)",
    "collision_strat_softstop": "软停止 (SoftStop)",
    "collision_strat_zeroforce": "零阻力释放 (ZeroForce)",
    "collision_strat_holdactual": "保持当前位置 (HoldActualPosition)",
    "collision_err_deg": "位置误差 (°):",
    "collision_cur_ma": "电流 (mA):",
    "collision_debounce": "防抖时间 (ms):",
    "collision_cache": "缓存时间 (ms):",
    "collision_auto_clear": "自动释放 (ms):",
    "btn_apply": "应用",
    "btn_reset_collision": "复位碰撞",
    "collision_status_prefix": "碰撞状态",
    "collision_status_enabled": "已开启",
    "collision_status_disabled": "已关闭",
    "collision_status_unsupported": "设备不支持",
    "collision_status_sdk_unsupported": "SDK不支持",
    "collision_status_active": "碰撞保护生效中",
    "vision_touch_tab": "视触觉",
    "vision_touch_sensor": "视触觉传感器",
    "vision_tactile_overview": "总览",
    "vision_tactile_depth_map": "深度图",
    "vision_tactile_3d_view": "3D 云图",
    "vision_tactile_marker": "标记点",
    "vision_tactile_images": "红外图像",
    "vision_tactile_slip_detection": "防滑检测",

    # FPS
    "fps_motor_prefix": "状态读取",
    "fps_touch_prefix": "触觉读取",
    "fps_ui_prefix": "GUI 更新频率",
    "fps_read_tooltip": (
        "统计最近 1 秒成功完成的读取次数；启动后首秒逐步填满窗口。"
        "状态读取包含位置、速度、电流和运行状态。"
        "GUI 更新频率统计界面分发次数，不是实际绘制帧率。"
        "这些数值不是总线帧率，也不是固件采样频率。"
    ),
    "touch_latency_timer_hint": (
        "FTDI 端口 {port} 的触觉采样为 {actual:.1f} Hz（目标 {target:.0f} Hz）。"
        "请检查 Windows 设备管理器 > 端口 > 端口设置 > 高级 > Latency Timer "
        "是否为 1 ms；传输或设备限制也可能导致频率下降。"
    ),
}


# Global instance
_i18n = None


def get_i18n() -> I18n:
    """Get internationalization manager instance"""
    global _i18n
    if _i18n is None:
        _i18n = I18n()
    return _i18n


def tr(key: str) -> str:
    """Translation shortcut function"""
    return get_i18n().translate(key)
