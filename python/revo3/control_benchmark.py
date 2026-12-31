"""Run the Revo3 control benchmark."""

if __package__:
    from .benchmark_common import cli
else:
    from benchmark_common import cli


if __name__ == "__main__":
    raise SystemExit(cli(control=True))
