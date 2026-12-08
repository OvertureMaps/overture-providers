"""Public Overture dataset license/policy configs, addressable by provider name."""

import json
from importlib.resources import files
from importlib.resources.abc import Traversable
from typing import Any, cast

_PACKAGE = __name__
_DATASETS = files(_PACKAGE) / "datasets"


def _path(provider: str) -> Traversable:
    return _DATASETS / f"{provider}.json"


def provider_names() -> list[str]:
    """Return the sorted provider labels that have a packaged config."""
    return sorted(
        p.name.removesuffix(".json")
        for p in _DATASETS.iterdir()
        if p.name.endswith(".json")
    )


def load_config(provider: str) -> dict[str, Any]:
    """Return the parsed config for ``provider`` (the JSON file stem).

    Raises ``KeyError`` if no config exists for that provider.
    """
    path = _path(provider)
    if "/" in provider or "\\" in provider or not path.is_file():
        raise KeyError(f"unknown provider: {provider!r}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_license_policy() -> dict[str, list[str]]:
    """Return the per-theme allowlist of license identifiers."""
    return cast(
        "dict[str, list[str]]",
        json.loads(
            (files(_PACKAGE) / "license_policy.json").read_text(encoding="utf-8")
        ),
    )


def load_license_priority() -> dict[str, dict[str, int]]:
    """Return the per-theme license merge ranks (lower is preferred)."""
    return cast(
        "dict[str, dict[str, int]]",
        json.loads(
            (files(_PACKAGE) / "license_priority.json").read_text(encoding="utf-8")
        ),
    )
