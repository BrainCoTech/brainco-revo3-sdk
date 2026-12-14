# Revo 3 Fingertip Vision-Tactile SDK

[English](README.md) | [简体中文](README.zh.md)

This directory is the unified entry point for Revo 3 independent vision-tactile fingertips. Check the delivery list to confirm which fingertip module is installed on your hand.

For hand control and main-link data, see the [Revo 3 hand Python examples and installation guide](../README.md).

| Fingertip option | Hand models | Left / right SKUs | Topology codes | SDK package | Guide |
| --- | --- | --- | --- | --- | --- |
| **W5** (Option 1) | `UV1`, `UV3`, `UV6` | `UVL1`/`UVR1`, `UVL3`/`UVR3`, `UVL6`/`UVR6` | `V1W5`, `V2W5`, `V0W5` | `bcvts-gel` 1.0.20 | [W5 guide](w5/README.md) |
| **W6** (Option 2) | `UV2`, `UV4`, `UV5` | `UVL2`/`UVR2`, `UVL4`/`UVR4`, `UVL5`/`UVR5` | `V1W6`, `V2W6`, `V0W6` | `bcvts-gel2` 2.3.2 | [W6 guide](w6/README.md) |

## Unified downloader

Use the unified downloader from this directory (`python/revo3_fingertip/`) to fetch or verify wheels by hand model (`--model`) or option (`--option`):

```sh
python download_revo3_fingertip_sdk.py --model UV1   # W5 (bcvts-gel 1.0.20)
python download_revo3_fingertip_sdk.py --model UV2   # W6 (bcvts-gel2 2.3.2)
sh download_revo3_fingertip_sdk.sh --option w6
```

Use `--list` to list available wheels, `--wheel FILENAME` to download for another platform, or `--all` with `--option` to fetch every wheel for that option.

## Lazy Python entry point

The loader is part of `revo3-examples` and requires Python 3.10 or later. On Python 3.9, install the fingertip wheel directly and follow the W5 or W6 guide.

From `python/revo3_fingertip/`, put the matching wheel in `./wheels` and install the corresponding extra.

```sh
python -m pip install --find-links ./wheels "..[w5]"      # W5
python -m pip install --find-links ./wheels "..[w6-viz]"  # W6 with viz
```

```python
from revo3_examples.revo3_fingertip import detect_fingertip_sdk, load_fingertip_sdk

sdk = load_fingertip_sdk("UV2")  # also accepts "w5", "UV1", "V1W5", or a hand SN containing UVL1-UVR6

# Or scan connected sensors across installed backends by fingertip sensor SN
option, sdk, sensor_sn = detect_fingertip_sdk()  # or detect_fingertip_sdk("YOUR_SENSOR_SN")
```

## Directory layout

- `w5/` — [W5 guide](w5/README.md) and examples (`bcvts-gel` 1.0.20 for `UV1`, `UV3`, `UV6`)
- `w6/` — [W6 guide](w6/README.md) and examples (`bcvts-gel2` 2.3.2 for `UV2`, `UV4`, `UV5`)

## License

The download scripts and examples in this directory use the [MIT license](LICENSE). Each downloaded fingertip wheel is subject to its own distribution terms.
