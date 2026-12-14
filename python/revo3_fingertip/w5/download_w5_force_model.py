#!/usr/bin/env python3
"""Download W5 force-estimation model files from COS using user-supplied credentials."""

from __future__ import annotations

import argparse
import os
from pathlib import Path, PureWindowsPath
import re
import sys

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
if str(_PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(_PYTHON_ROOT))

from revo3_fingertip import load_fingertip_sdk

_SERIAL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_PATH_COMPONENT_PATTERN = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")


def _require_env_or_arg(value: str | None, env_name: str, label: str) -> str:
    resolved = value or os.environ.get(env_name, "").strip()
    if not resolved:
        raise ValueError(f"Missing {label}. Set {env_name} or pass the matching CLI option.")
    return resolved


def _resolve_serials(explicit_sns: list[str] | None) -> list[str]:
    if explicit_sns:
        serials = [item.strip() for raw in explicit_sns for item in raw.split(",") if item.strip()]
        if not serials:
            raise ValueError("--sn did not contain any valid serial number.")
        return serials

    sdk = load_fingertip_sdk("w5")
    serials = list(sdk.VTSDeviceFinder().get_sns())
    if not serials:
        raise RuntimeError("No connected W5 fingertip sensor detected. Connect a sensor or pass --sn.")
    return serials


def _download_sn_folder(
    client,
    bucket: str,
    folder: str,
    sn: str,
    output_dir: Path,
) -> list[Path]:
    if not _SERIAL_PATTERN.fullmatch(sn) or PureWindowsPath(sn).is_reserved():
        raise ValueError(f"Invalid sensor serial number: {sn!r}")
    sensor_dir = output_dir.resolve() / sn
    if sensor_dir.is_symlink():
        raise ValueError(f"Sensor output directory is a symbolic link: {sensor_dir}")

    prefix_parts = [part for part in (folder.strip("/"), sn) if part]
    prefix = "/".join(prefix_parts) + "/"
    downloaded: list[Path] = []
    marker = ""

    while True:
        response = client.list_objects(Bucket=bucket, Prefix=prefix, Marker=marker, MaxKeys=1000)
        contents = response.get("Contents") or []
        for entry in contents:
            key = entry.get("Key", "")
            if not key or key.endswith("/"):
                continue
            if not key.startswith(prefix):
                raise ValueError(f"Unexpected object outside sensor prefix: {key!r}")
            parts = key[len(prefix):].split("/")
            if any(
                not _PATH_COMPONENT_PATTERN.fullmatch(part)
                or part.endswith(".")
                or PureWindowsPath(part).is_reserved()
                for part in parts
            ):
                raise ValueError(f"Invalid model object path: {key!r}")
            target = sensor_dir.joinpath(*parts)
            if target.resolve() != target:
                raise ValueError(f"Model output path resolves through a link: {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            client.download_file(Bucket=bucket, Key=key, DestFilePath=str(target))
            downloaded.append(target)
        if response.get("IsTruncated") == "true":
            marker = response.get("NextMarker") or contents[-1]["Key"]
        else:
            break

    if not downloaded:
        raise LookupError(f"No model files found in bucket '{bucket}' under prefix '{prefix}'.")
    return downloaded


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Credentials are read from REVO3_W5_COS_SECRET_ID, REVO3_W5_COS_SECRET_KEY, "
            "REVO3_W5_COS_REGION, REVO3_W5_COS_BUCKET, and optional REVO3_W5_COS_FOLDER."
        ),
    )
    parser.add_argument("--sn", action="append", help="sensor SN (comma-separated or repeated); auto-scans if omitted")
    parser.add_argument("--secret-id", help="COS SecretId (default: REVO3_W5_COS_SECRET_ID)")
    parser.add_argument("--secret-key", help="COS SecretKey (default: REVO3_W5_COS_SECRET_KEY)")
    parser.add_argument("--region", help="COS Region, e.g. ap-shanghai (default: REVO3_W5_COS_REGION)")
    parser.add_argument("--bucket", help="COS Bucket (default: REVO3_W5_COS_BUCKET)")
    parser.add_argument("--folder", default=os.environ.get("REVO3_W5_COS_FOLDER", ""), help="optional COS folder prefix")
    parser.add_argument("--output-dir", type=Path, default=Path.cwd() / "models" / "force")
    args = parser.parse_args()

    try:
        secret_id = _require_env_or_arg(args.secret_id, "REVO3_W5_COS_SECRET_ID", "COS SecretId")
        secret_key = _require_env_or_arg(args.secret_key, "REVO3_W5_COS_SECRET_KEY", "COS SecretKey")
        region = _require_env_or_arg(args.region, "REVO3_W5_COS_REGION", "COS Region")
        bucket = _require_env_or_arg(args.bucket, "REVO3_W5_COS_BUCKET", "COS Bucket")
        serials = _resolve_serials(args.sn)

        try:
            from qcloud_cos import CosConfig, CosS3Client
        except ImportError as exc:
            raise ImportError(
                "cos-python-sdk-v5 (qcloud_cos) is required. Install the bcvts-gel wheel first."
            ) from exc

        client = CosS3Client(CosConfig(Region=region, SecretId=secret_id, SecretKey=secret_key))
        for sn in serials:
            files = _download_sn_folder(client, bucket, args.folder, sn, args.output_dir)
            print(f"Downloaded {len(files)} file(s) for {sn} -> {args.output_dir / sn}")
    except (OSError, ValueError, RuntimeError, LookupError, ImportError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
