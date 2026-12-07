"""The interface every HTTP address source adapter implements."""

from __future__ import annotations

import datetime
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Optional

JsonObject = Mapping[str, object]


def require_str(d: JsonObject, key: str) -> str:
    """Return ``d[key]``; ``KeyError`` if absent, ``TypeError`` if not a string."""
    value = d[key]
    if not isinstance(value, str):
        raise TypeError(f"{key!r} must be a string, got {type(value).__name__}")
    return value


def optional_str(d: JsonObject, key: str) -> str | None:
    """Return ``d[key]`` if present and not ``None``; ``TypeError`` if not a string."""
    return None if d.get(key) is None else require_str(d, key)


def optional_str_list(d: JsonObject, key: str) -> list[str]:
    """Return ``d[key]`` as a list of strings, or ``[]`` if absent or ``None``."""
    value = d.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise TypeError(f"{key!r} must be a list of strings")
    return [str(v) for v in value]


def optional_object(d: JsonObject, key: str) -> JsonObject:
    """Return the nested object at ``d[key]``, or ``{}`` if absent or ``None``."""
    value = d.get(key)
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"{key!r} must be an object, got {type(value).__name__}")
    return {str(k): v for k, v in value.items()}


@dataclass(frozen=True)
class CollectPlan:
    """What a collect job fetches for one resource, and where it lands.

    ``http_download`` fetches ``url``. ``http_signed_api`` asks ``api_url``
    for a short-lived signed URL inside the collect job, so it can't expire
    between planning and download.
    """

    strategy: Literal["http_download", "http_signed_api"]
    version: str
    filename: str
    url: Optional[str] = None
    api_url: Optional[str] = None


class HttpSource(ABC):
    """An address resource collected over HTTP.

    Subclasses set ``provider`` and ``name`` (the dataset's provider and
    resource labels) and implement ``plan``.
    """

    provider: str
    name: str

    @abstractmethod
    def plan(self, run_date: datetime.date) -> CollectPlan:
        """Resolve the URL and version to collect for a run on ``run_date``."""

    def _download_plan(self, url: str, version: str) -> CollectPlan:
        # ZIP archives land as source.zip and are extracted at ingest time.
        filename = (
            "source.zip"
            if url.lower().endswith(".zip")
            else (getattr(self, "filename", None) or "source")
        )
        return CollectPlan("http_download", version, filename, url=url)
