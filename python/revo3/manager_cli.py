"""Compatibility entry point. Use device_diagnostics.py for new integrations."""

if __name__ == "__main__":
    import runpy
    from pathlib import Path

    runpy.run_path(str(Path(__file__).with_name("device_diagnostics.py")), run_name="__main__")
elif __package__:
    from .device_diagnostics import *
else:
    from device_diagnostics import *
