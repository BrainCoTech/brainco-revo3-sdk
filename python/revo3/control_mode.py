"""Compatibility entry point. Use hand_control_mode.py for new integrations."""

if __name__ == "__main__":
    import runpy
    from pathlib import Path

    runpy.run_path(str(Path(__file__).with_name("hand_control_mode.py")), run_name="__main__")
elif __package__:
    from .hand_control_mode import *
else:
    from hand_control_mode import *
