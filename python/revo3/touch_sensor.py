"""Compatibility entry point. Use touch_read.py for new integrations."""

if __name__ == "__main__":
    import runpy
    from pathlib import Path

    runpy.run_path(str(Path(__file__).with_name("touch_read.py")), run_name="__main__")
elif __package__:
    from .touch_read import *
else:
    from touch_read import *
