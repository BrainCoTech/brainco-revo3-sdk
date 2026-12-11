#!/usr/bin/env python3
"""Download and verify Revo 3 fingertip SDK wheels by option (w5/w6) or hand model (UV1-UV6)."""

from __future__ import annotations

import argparse
import hashlib
from http.client import HTTPException
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import urlopen

_PYTHON_ROOT = Path(__file__).resolve().parent.parent
if str(_PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(_PYTHON_ROOT))

from revo3_fingertip import FINGERTIP_SPECS, resolve_fingertip_option

W5_BASE_URL = os.environ.get(
    "REVO3_FINGERTIP_W5_BASE_URL",
    "https://app.brainco.cn/universal/bc-revo3-sdk/revo3-vision/v1.0.20/",
)
W6_BASE_URL = os.environ.get(
    "REVO3_FINGERTIP_W6_BASE_URL",
    "https://app.brainco.cn/universal/bc-revo3-sdk/revo3-vision/v2.3.2/",
)

OPTION_BASE_URLS = {
    "w5": W5_BASE_URL.rstrip("/") + "/",
    "w6": W6_BASE_URL.rstrip("/") + "/",
}

W5_CHECKSUMS = {
    "bcvts_gel-1.0.20-0e701-py3-none-linux_x86_64.whl":
        "9815b746c6deb8222bdde594e8973d80a2468df08038d2cd5de89431aabfd578",
    "bcvts_gel-1.0.20-0e701-py3-none-win_amd64.whl":
        "6a030e4593f72510c22a789ad000c9e16b033ea69e266a3ab5677fcdfebaa6eb",
}

W6_CHECKSUMS = {
    "bcvts_gel2-2.3.2-cp310-cp310-manylinux_2_31_aarch64.whl":
        "26a45ec09b5063e48e5654699d5fd7d6cc399270b0c5d14afc21f3b2ce80f285",
    "bcvts_gel2-2.3.2-cp310-cp310-manylinux_2_31_x86_64.whl":
        "53156fb7dbaeae87acd989ff1d6b4238c96e907c37b4d12f0ceffad73ab2b91b",
    "bcvts_gel2-2.3.2-cp310-cp310-win_amd64.whl":
        "099be1bf182d20fdb36dce20aba9f76399bb282884eab2c6ac4190283505e430",
    "bcvts_gel2-2.3.2-cp312-cp312-manylinux_2_31_x86_64.whl":
        "3a8c0f344bd63c7b5f1f56b7b897a4f56c72981c54f896716e60be328942e92c",
    "bcvts_gel2-2.3.2-cp312-cp312-win_amd64.whl":
        "ff7b569cb93e8fb60663dab3454cdec154df82055e68337785f1a664f758d037",
    "bcvts_gel2-2.3.2-cp39-cp39-manylinux_2_31_x86_64.whl":
        "21c9f798c3102ae4378c1102c5a76de72375c725443e54ef65f24f7e9c8b9d63",
    "bcvts_gel2-2.3.2-cp39-cp39-win_amd64.whl":
        "b68f6b1c77da0054e786f3215ded4ebcd7714097a57b0637a842e4e75e2285b7",
}

OPTION_CHECKSUMS = {
    "w5": W5_CHECKSUMS,
    "w6": W6_CHECKSUMS,
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_cpython_64() -> None:
    if platform.python_implementation() != "CPython" or sys.maxsize <= 2**32:
        raise ValueError("These wheels require a 64-bit CPython interpreter.")


def _check_linux_glibc() -> None:
    try:
        libc_name, libc_version = os.confstr("CS_GNU_LIBC_VERSION").split()
        glibc = tuple(int(part) for part in libc_version.split(".")[:2])
    except (AttributeError, OSError, ValueError):
        libc_name, glibc = "", ()
    if libc_name != "glibc" or glibc < (2, 31):
        raise ValueError(
            "The Linux wheel requires glibc 2.31 or newer. "
            "Use --wheel to download for a different machine."
        )


def wheel_for_host(option: str) -> str:
    _check_cpython_64()
    system = platform.system()
    machine = platform.machine().lower()
    if option == "w5":
        if not ((3, 9) <= sys.version_info[:2] <= (3, 13)):
            raise ValueError(
                f"W5 (bcvts-gel 1.0.20) supports CPython 3.9-3.13, got {sys.version_info.major}.{sys.version_info.minor}."
            )
        w5_targets = {
            ("Windows", "amd64"): "bcvts_gel-1.0.20-0e701-py3-none-win_amd64.whl",
            ("Windows", "x86_64"): "bcvts_gel-1.0.20-0e701-py3-none-win_amd64.whl",
            ("Linux", "x86_64"): "bcvts_gel-1.0.20-0e701-py3-none-linux_x86_64.whl",
        }
        name = w5_targets.get((system, machine))
        if name:
            return name
        raise ValueError(
            f"No W5 wheel for {system} {machine}. Use --list to see available wheels."
        )

    python_tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
    platforms = {
        ("Windows", "amd64"): "win_amd64",
        ("Windows", "x86_64"): "win_amd64",
        ("Linux", "x86_64"): "manylinux_2_31_x86_64",
        ("Linux", "aarch64"): "manylinux_2_31_aarch64",
        ("Linux", "arm64"): "manylinux_2_31_aarch64",
    }
    target = platforms.get((system, machine))
    if target:
        name = f"bcvts_gel2-2.3.2-{python_tag}-{python_tag}-{target}.whl"
        if name in W6_CHECKSUMS:
            if system == "Linux":
                _check_linux_glibc()
            return name
    raise ValueError(
        f"No W6 wheel for {system} {machine} {python_tag}. "
        "Use --list to see available wheels or --wheel to download for a different machine."
    )


def download(option: str, name: str, directory: Path) -> None:
    target = directory / name
    expected = OPTION_CHECKSUMS[option][name]
    if target.exists():
        if sha256(target) == expected:
            print(f"Verified: {target}")
            return
        raise ValueError(f"Existing file has a different SHA-256: {target}")

    base_url = OPTION_BASE_URLS[option]
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as output:
            temporary = Path(output.name)
            with urlopen(base_url + name, timeout=60) as response:
                shutil.copyfileobj(response, output, 1024 * 1024)
        if sha256(temporary) != expected:
            raise ValueError(f"SHA-256 mismatch: {name}")
        temporary.replace(target)
        print(f"Downloaded and verified: {target}")
    except HTTPError as error:
        if option == "w5" and error.code == 404:
            raise ValueError(
                f"W5 wheel '{name}' is not yet published at {base_url}. "
                "Place the offline wheel in --output-dir to verify its SHA-256, "
                "or set REVO3_FINGERTIP_W5_BASE_URL."
            ) from error
        raise
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _resolve_option(args: argparse.Namespace) -> str:
    if args.wheel:
        for option, checksums in OPTION_CHECKSUMS.items():
            if args.wheel in checksums:
                return option
        raise ValueError(f"Unknown wheel filename: {args.wheel}")
    target = args.model or args.option
    if not target:
        raise ValueError("Specify --option (w5|w6) or --model (e.g. UV1, UV2, UVL5).")
    return resolve_fingertip_option(target)


def main() -> int:
    all_wheels = {name: opt for opt, items in OPTION_CHECKSUMS.items() for name in items}
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Options: w5 (UV1/UV3/UV6, bcvts-gel 1.0.20) | "
            "w6 (UV2/UV4/UV5, bcvts-gel2 2.3.2)."
        ),
    )
    target_group = parser.add_mutually_exclusive_group()
    target_group.add_argument("--option", choices=sorted(FINGERTIP_SPECS), help="fingertip option (w5 or w6)")
    target_group.add_argument("--model", help="hand model, SKU, or topology code (e.g. UV1, UVL2, V0W6)")

    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--all", action="store_true", help="download all wheels for the selected option")
    selection.add_argument("--list", action="store_true", help="list available wheel filenames")
    selection.add_argument("--wheel", choices=sorted(all_wheels), help="download or verify one specified wheel")
    parser.add_argument("--output-dir", type=Path, default=Path.cwd() / "wheels")
    args = parser.parse_args()

    if args.list:
        if args.model or args.option:
            option = resolve_fingertip_option(args.model or args.option)
            print(*OPTION_CHECKSUMS[option], sep="\n")
        else:
            for option, items in OPTION_CHECKSUMS.items():
                for name in items:
                    print(f"[{option}] {name}")
        return 0

    try:
        option = _resolve_option(args)
        names = list(OPTION_CHECKSUMS[option]) if args.all else [args.wheel or wheel_for_host(option)]
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name in names:
            download(option, name, args.output_dir)
    except (OSError, HTTPException, ValueError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
