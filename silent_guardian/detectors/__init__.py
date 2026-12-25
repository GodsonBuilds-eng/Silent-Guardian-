"""Anomaly detectors. Importing this package registers all built-ins.

External plug-ins: set ``GUARDIAN_PLUGINS=my_pkg.my_detectors,other.module``
and those modules are imported (and their ``@register`` classes picked up)
when the guardian starts.
"""

from __future__ import annotations

import importlib
import os

from silent_guardian.detectors.base import (
    Detector,
    DetectorContext,
    build_detectors,
    ramp,
    register,
    registered,
)
from silent_guardian.detectors import battery, explanations, route, stops, timing  # noqa: F401


def load_plugins(modules: str | None = None) -> list[str]:
    loaded = []
    for name in (modules if modules is not None else os.environ.get("GUARDIAN_PLUGINS", "")).split(","):
        name = name.strip()
        if name:
            importlib.import_module(name)
            loaded.append(name)
    return loaded


__all__ = [
    "Detector", "DetectorContext", "build_detectors", "load_plugins", "ramp", "register", "registered",
]
