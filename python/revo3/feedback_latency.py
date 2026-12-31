"""Compatibility entry point. Use read_benchmark.py for new integrations."""

if __name__ == "__main__":
    import runpy
    from pathlib import Path

    runpy.run_path(str(Path(__file__).with_name("read_benchmark.py")), run_name="__main__")
elif __package__:
    from .read_benchmark import *
else:
    from read_benchmark import *
