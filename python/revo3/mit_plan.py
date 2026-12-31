"""Compatibility entry point. Use mit_control.py for new integrations."""

if __name__ == "__main__":
    import runpy
    from pathlib import Path

    runpy.run_path(str(Path(__file__).with_name("mit_control.py")), run_name="__main__")
elif __package__:
    from .mit_control import *
else:
    from mit_control import *
