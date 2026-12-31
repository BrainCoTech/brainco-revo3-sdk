"""Compatibility entry point. Use finger_gesture_demo.py for new integrations."""

if __name__ == "__main__":
    import runpy
    from pathlib import Path

    runpy.run_path(str(Path(__file__).with_name("finger_gesture_demo.py")), run_name="__main__")
elif __package__:
    from .finger_gesture_demo import *
else:
    from finger_gesture_demo import *
