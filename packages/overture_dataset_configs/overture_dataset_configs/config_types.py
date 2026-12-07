"""Static types for the JSON shape of dataset config files.

These mirror the strict pydantic models in ``schema`` but stay permissive
(``total=False``) because ``Dataset`` loads files without validating them.
They exist for the type checker only; nothing here validates at runtime.
"""

from __future__ import annotations

from typing import Required, TypedDict


class UrlPairData(TypedDict, total=False):
    primary: str
    archive: str


class ProviderData(TypedDict, total=False):
    label: Required[str]
    name: Required[str]
    url: UrlPairData


class LicenseData(TypedDict, total=False):
    url: UrlPairData
    type: str | None
    requires_attribution: bool
    text: str
    attribution: str


class CoverageAreaData(TypedDict, total=False):
    iso_3166_1: Required[str]
    # A list appears in unvalidated configs; the schema requires a string.
    iso_3166_2: str | list[str] | None


class CoverageData(TypedDict, total=False):
    areas: list[CoverageAreaData]
    description: str


class DataDownloadData(TypedDict, total=False):
    type: str
    url: Required[str]
    endpoint: str
    region: str | None


class RefreshScheduleData(TypedDict, total=False):
    frequency: str
    source: str | None
    type: str | None
    month: list[int] | None


class ApiData(TypedDict, total=False):
    url: Required[str]


class DeliveryData(TypedDict, total=False):
    method: str
    direction: str
    auth: str
    trigger: str
    formats: list[str]


class CollectionData(TypedDict, total=False):
    data_location: UrlPairData
    data_download: DataDownloadData | None
    delivery: DeliveryData | None
    license: LicenseData | None
    coverage: CoverageData
    refresh_schedule: RefreshScheduleData | None
    known_issues: str | None
    notes: str
    api: ApiData | None
    extras: dict[str, str] | None


class ResourceData(TypedDict, total=False):
    label: Required[str]
    name: Required[str]
    themes: list[str]
    collection: CollectionData
    # Free-form pipeline configs; intentionally unvalidated.
    ingestion: dict[str, object]
    matching: dict[str, object]


class DatasetFileData(TypedDict, total=False):
    provider: Required[ProviderData]
    themes: list[str]
    delivery: DeliveryData
    resources: list[ResourceData]
