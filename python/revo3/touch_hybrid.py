"""Compatibility entry point. Use touch_config.py for new integrations."""

if __package__:
    from .touch_config import *
else:
    from touch_config import *


if __name__ == "__main__":
    import asyncio

    asyncio.run(run(parse_args()))
