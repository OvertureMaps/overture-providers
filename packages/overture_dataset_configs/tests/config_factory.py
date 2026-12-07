"""Builders for minimal schema-valid dataset config files used across tests."""

import json
from pathlib import Path
from typing import Any

EMPTY_URLS = {"primary": "", "archive": ""}


def license_(type_: str | None) -> dict[str, Any]:
    return {
        "type": type_,
        "url": EMPTY_URLS,
        "requires_attribution": False,
        "text": "",
        "attribution": "",
    }


def resource(
    label: str,
    collection: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """A minimal schema-valid resource; ``collection`` overrides its defaults."""
    return {
        "label": label,
        "name": label.title(),
        "collection": {
            "data_location": EMPTY_URLS,
            "license": None,
            "coverage": {"areas": [{"iso_3166_1": "GLOBAL"}], "description": ""},
            "notes": "",
            **(collection or {}),
        },
        "ingestion": {},
        "matching": {},
        **extra,
    }


def write_dataset(
    tmp_path: Path, label: str, resources: list[dict[str, Any]], **extra: Any
) -> Path:
    """Write ``<label>.json`` with the given resources and return its path."""
    data = {
        "provider": {"label": label, "name": label.title(), "url": EMPTY_URLS},
        "resources": resources,
        **extra,
    }
    path = tmp_path / f"{label}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path
