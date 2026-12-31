#!/usr/bin/env python3
"""
BC Revo3 SDK GUI - Modern Control Interface
Supports Revo3 protocols and device types

Usage:
    python main.py                                # Auto-detect
    python main.py --modbus                       # Only scan Modbus/RS-485
"""

import argparse
import json
import logging
import signal
import sys
from pathlib import Path

# Suppress pyqtgraph disconnect warnings (PySide6 compatibility issue)
import warnings
warnings.filterwarnings("ignore", message="Failed to disconnect.*", category=RuntimeWarning)

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from gui.runtime_support import (
    environment_report,
    export_support_bundle,
    install_exception_logging,
    prepare_logging,
)


def main(argv=None):
    """Main entry point"""
    # Parse command-line arguments
    parser = argparse.ArgumentParser(description="BC Revo3 SDK GUI")
    parser.add_argument("--check", action="store_true", help="Check GUI dependencies without opening devices")
    parser.add_argument("--diagnostics", type=Path, help="Export an offline environment ZIP and exit")
    parser.add_argument("--modbus", "--revo3-modbus", action="store_true",
                        help="Only scan Modbus/RS-485 devices (hides other protocols)")
    parser.add_argument("--mock", nargs="?", const="UT1", default=None,
                        help="Simulate a hand by product code, e.g. UT1, UT1-451, UT2, UT2-323, UF1, UF2, UF3, UV1 to UV4")
    parser.add_argument("--canfd", nargs="?", const="", default=None,
                        help="Start in CANFD mode, optionally specifying the adapter port name")
    args = parser.parse_args(argv)
    if args.diagnostics:
        try:
            print(export_support_bundle(args.diagnostics))
            return 0
        except OSError as error:
            print(f"Cannot export diagnostics: {error}", file=sys.stderr)
            return 1
    report = environment_report(check_imports=True)
    missing = [name for name, entry in report["packages"].items() if not entry["import_ok"]]
    sdk_report = report["packages"]["bc-revo3-sdk"]
    compatibility_error = sdk_report.get("compatibility_error")
    if args.check:
        print(json.dumps(report, indent=2))
        return 1 if missing or compatibility_error else 0
    if compatibility_error:
        print(compatibility_error, file=sys.stderr)
        return 1
    if missing:
        print(json.dumps(report, indent=2), file=sys.stderr)
        print("From the repository or extracted example bundle root, install GUI dependencies with:\n"
              "python -m pip install './python[gui]'",
              file=sys.stderr)
        return 1
    try:
        log_directory = prepare_logging()
        import logger as example_logger
    except OSError as error:
        print(f"Cannot initialize GUI logs: {error}. Set REVO3_LOG_DIR to a writable directory.", file=sys.stderr)
        return 1
    install_exception_logging()
    try:
        return run_gui(args, report, log_directory)
    except Exception:
        logging.getLogger().exception("GUI startup failed")
        print(f"GUI startup failed. Logs: {example_logger.log_filename}", file=sys.stderr)
        return 1


def run_gui(args, report, log_directory):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from gui.main_window import MainWindow
    # Enable high DPI scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    
    app = QApplication(sys.argv)
    app.setApplicationName("BC Revo3 SDK")
    app.setOrganizationName("BrainCo")
    app.setApplicationVersion(report["packages"]["bc-revo3-sdk"]["native_version"])
    logging.getLogger().info("GUI started; log directory: %s", log_directory)
    
    # Handle Ctrl+C gracefully
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    
    # Dynamic dark/light theme stylesheet application
    from gui.styles import is_dark_mode, get_theme_stylesheet
    is_dark = is_dark_mode()
    app.setStyleSheet(get_theme_stylesheet(is_dark))
    
    # Create and show main window
    window = MainWindow(
        revo3_modbus=args.modbus,
        mock_type=args.mock,
        canfd=args.canfd,
    )
    window.show()
    
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
