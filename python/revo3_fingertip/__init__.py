"""Lazy-loaded entry point for Revo 3 independent vision-tactile fingertip SDKs."""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import re
from types import ModuleType


@dataclass(frozen=True)
class FingertipSDKSpec:
    """Metadata describing a fingertip SDK option and its supported hand models."""

    option: str
    package_name: str
    module_name: str
    version: str
    models: tuple[str, ...]
    skus: tuple[str, ...]
    topology_codes: tuple[str, ...]


FINGERTIP_SPECS: dict[str, FingertipSDKSpec] = {
    "w5": FingertipSDKSpec(
        option="w5",
        package_name="bcvts-gel",
        module_name="bcvts_gel",
        version="1.0.20",
        models=("UV1", "UV3", "UV6"),
        skus=("UVL1", "UVR1", "UVL3", "UVR3", "UVL6", "UVR6"),
        topology_codes=("V1W5", "V2W5", "V0W5"),
    ),
    "w6": FingertipSDKSpec(
        option="w6",
        package_name="bcvts-gel2",
        module_name="bcvts_gel2",
        version="2.3.2",
        models=("UV2", "UV4", "UV5"),
        skus=("UVL2", "UVR2", "UVL4", "UVR4", "UVL5", "UVR5"),
        topology_codes=("V1W6", "V2W6", "V0W6"),
    ),
}

MODEL_TO_OPTION: dict[str, str] = {
    alias.upper(): spec.option
    for spec in FINGERTIP_SPECS.values()
    for alias in (spec.option, *spec.models, *spec.skus, *spec.topology_codes)
}

_HAND_SKU_IN_SN_RE = re.compile(r"UV[LR][1-6]")

__all__ = [
    "FINGERTIP_SPECS",
    "MODEL_TO_OPTION",
    "FingertipSDKSpec",
    "detect_fingertip_sdk",
    "get_fingertip_spec",
    "load_fingertip_sdk",
    "resolve_fingertip_option",
    "w5",
    "w6",
]


def resolve_fingertip_option(target: str) -> str:
    """Resolve an option, hand model, SKU, topology code, or hand SN to 'w5' or 'w6'."""
    key = target.strip().upper()
    if key in MODEL_TO_OPTION:
        return MODEL_TO_OPTION[key]
    sku_matches = set(_HAND_SKU_IN_SN_RE.findall(key))
    if len(sku_matches) == 1:
        return MODEL_TO_OPTION[next(iter(sku_matches))]
    supported = ", ".join(sorted(MODEL_TO_OPTION))
    raise ValueError(
        f"Unsupported fingertip target '{target}'. Expected one of ({supported}) "
        "or a hand serial number containing UVL1-UVR6."
    )


def get_fingertip_spec(target: str) -> FingertipSDKSpec:
    """Return the SDK specification for an option, model, SKU, topology code, or hand SN."""
    return FINGERTIP_SPECS[resolve_fingertip_option(target)]


def load_fingertip_sdk(target: str) -> ModuleType:
    """Lazily import and return the fingertip SDK module matching the given target or hand SN."""
    spec = get_fingertip_spec(target)
    try:
        return importlib.import_module(spec.module_name)
    except ImportError as exc:
        raise ImportError(
            f"Fingertip SDK '{spec.package_name}' ({spec.version}) for {spec.option.upper()} "
            f"({', '.join(spec.models)}) is not installed. Download and install the matching wheel "
            f"with 'python download_revo3_fingertip_sdk.py --option {spec.option}'."
        ) from exc


def _scan_installed_option(option: str) -> tuple[ModuleType, list[str]] | None:
    """Import an installed backend on demand and return its connected sensor serial numbers."""
    spec = FINGERTIP_SPECS[option]
    try:
        module = importlib.import_module(spec.module_name)
    except ImportError:
        return None
    if option == "w5":
        serials = list(module.VTSDeviceFinder().get_sns())
    else:
        serials = [str(sn) for sn in module.Sensor.scanSerialNumber()]
    return module, serials


def detect_fingertip_sdk(sensor_sn: str | None = None) -> tuple[str, ModuleType, str]:
    """Scan installed fingertip backends and return (option, sdk_module, matched_sensor_sn)."""
    installed_options: list[str] = []
    matches: list[tuple[str, ModuleType, str]] = []

    for option in FINGERTIP_SPECS:
        scanned = _scan_installed_option(option)
        if scanned is None:
            continue
        installed_options.append(option)
        module, serials = scanned
        if sensor_sn is not None:
            if sensor_sn in serials:
                matches.append((option, module, sensor_sn))
        else:
            for serial in serials:
                matches.append((option, module, serial))

    if not installed_options:
        raise ImportError(
            "Neither W5 (bcvts-gel) nor W6 (bcvts-gel2) fingertip SDK is installed."
        )
    if not matches:
        detail = f" matching sensor SN '{sensor_sn}'" if sensor_sn else ""
        raise LookupError(
            f"No connected fingertip sensor{detail} found across installed backends: "
            f"{', '.join(installed_options)}."
        )
    if len(matches) > 1:
        summary = ", ".join(f"{opt}:{sn}" for opt, _, sn in matches)
        raise LookupError(
            f"Multiple fingertip sensors matched ({summary}). Pass an explicit sensor_sn or option."
        )
    return matches[0]


def __getattr__(name: str) -> ModuleType:
    """Support lazy attribute imports such as `from revo3_fingertip import w5, w6`."""
    if name in FINGERTIP_SPECS:
        return load_fingertip_sdk(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
