#!/usr/bin/env python3
"""Download verified Revo 3 UV2/UV4/UV5 fingertip sensor SDK 2.3.2 wheels."""
import argparse
import hashlib
from http.client import HTTPException
import os
import platform
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.request import urlopen

BASE_URL = "https://app.brainco.cn/universal/bc-revo3-sdk/revo3-vision/v2.3.2/"
CHECKSUMS = {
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


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wheel_for_host():
    system = platform.system()
    machine = platform.machine().lower()
    python_tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
    platforms = {
        ("Windows", "amd64"): "win_amd64",
        ("Windows", "x86_64"): "win_amd64",
        ("Linux", "x86_64"): "manylinux_2_31_x86_64",
        ("Linux", "aarch64"): "manylinux_2_31_aarch64",
        ("Linux", "arm64"): "manylinux_2_31_aarch64",
    }
    target = platforms.get((system, machine))
    if platform.python_implementation() == "CPython" and target:
        name = f"bcvts_gel2-2.3.2-{python_tag}-{python_tag}-{target}.whl"
        if name in CHECKSUMS:
            if sys.maxsize <= 2**32:
                raise ValueError("This wheel requires a 64-bit CPython interpreter.")
            if system == "Linux":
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
            return name
    raise ValueError(
        f"No wheel for {system} {machine} {python_tag}. "
        "Use --list to see available wheels or --wheel to download for a different machine."
    )


def download(name, directory):
    target = directory / name
    expected = CHECKSUMS[name]
    if target.exists():
        if sha256(target) == expected:
            print(f"Verified: {target}")
            return
        raise ValueError(f"Existing file has a different SHA-256: {target}")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as output:
            temporary = Path(output.name)
            with urlopen(BASE_URL + name, timeout=60) as response:
                shutil.copyfileobj(response, output, 1024 * 1024)
        if sha256(temporary) != expected:
            raise ValueError(f"SHA-256 mismatch: {name}")
        temporary.replace(target)
        print(f"Downloaded and verified: {target}")
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="SKU variants: UVL2/UVR2, UVL4/UVR4, UVL5/UVR5. Confirm the installed module against your delivery list.",
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--all", action="store_true", help="download all seven platform wheels")
    selection.add_argument("--list", action="store_true", help="list available wheel filenames")
    selection.add_argument("--wheel", choices=CHECKSUMS, help="download one specified wheel")
    parser.add_argument("--output-dir", type=Path, default=Path.cwd() / "wheels")
    args = parser.parse_args()
    if args.list:
        print(*CHECKSUMS, sep="\n")
        return 0
    try:
        names = list(CHECKSUMS) if args.all else [args.wheel or wheel_for_host()]
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name in names:
            download(name, args.output_dir)
    except (OSError, HTTPException, ValueError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
