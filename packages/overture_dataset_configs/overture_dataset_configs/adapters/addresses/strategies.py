"""Fetch strategies shared by more than one address provider."""

from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Optional
from urllib.parse import parse_qs, urlparse

import requests
from overture_core.versioning import parse_http_last_modified_version
from typing_extensions import Self, override

from overture_dataset_configs._json import (
    JsonObject,
    optional_str,
    optional_str_list,
    require_str,
)
from overture_dataset_configs.adapters.addresses._versioning import date_version
from overture_dataset_configs.adapters.addresses.base import (
    CollectPlan,
    HttpSource,
    collection_of,
)
from overture_dataset_configs.config_types import CoverageAreaData
from overture_dataset_configs.dataset import Dataset


class OAResourceConfig:
    def __init__(
        self,
        source: str,
        batch_api: str,
        batch_bucket: str,
        label: Optional[str] = None,
        handler: Optional[str] = None,
        subdivision_code: Optional[str] = None,
        address_level_fields: Optional[list[str]] = None,
        dataset: Optional[str] = None,
    ) -> None:
        self.source = source
        self.batch_api = batch_api
        self.batch_bucket = batch_bucket
        self.label = label
        self.handler = handler
        self._subdivision_code = subdivision_code
        self.address_level_fields = address_level_fields or []
        self.dataset = dataset

    @classmethod
    def from_dict(cls, d: JsonObject) -> "OAResourceConfig":
        return cls(
            source=require_str(d, "source"),
            batch_api=require_str(d, "batch_api"),
            batch_bucket=require_str(d, "batch_bucket"),
            label=optional_str(d, "label"),
            handler=optional_str(d, "handler"),
            subdivision_code=optional_str(d, "subdivision_code"),
            address_level_fields=optional_str_list(d, "address_level_fields"),
            dataset=optional_str(d, "dataset"),
        )

    @property
    def country(self) -> str:
        return self.source.split("/")[0].upper()

    @property
    def subdivision_code(self) -> Optional[str]:
        return self._subdivision_code


def area_subdivision(area: CoverageAreaData) -> str | None:
    """The area's ISO 3166-2 code, or ``None`` if unset or empty.

    The schema types it as a string; a list from an unvalidated config yields
    its first entry.
    """
    subdivision = area.get("iso_3166_2")
    if isinstance(subdivision, list):
        subdivision = subdivision[0] if subdivision else None
    return None if subdivision is None or subdivision == "" else subdivision


def _coverage_ids(dataset: Dataset) -> tuple[str, str | None]:
    """The first coverage area's ISO 3166-1 country and optional ISO 3166-2 subdivision."""
    areas = collection_of(dataset).get("coverage", {}).get("areas", [])
    if not areas:
        raise ValueError(f"No coverage area for dataset '{dataset.dataset_id}'")
    area = areas[0]
    return area["iso_3166_1"], area_subdivision(area)


class HttpResourceConfig(HttpSource):
    def __init__(
        self,
        name: str,
        url: str,
        provider: str,
        country: str,
        subdivision: Optional[str] = None,
    ) -> None:
        self.name = name
        self.url = url
        self.provider = provider
        self.country = country
        self.subdivision = subdivision

    @classmethod
    @override
    def from_dataset(cls, dataset: Dataset) -> Self:
        country, subdivision = _coverage_ids(dataset)
        return cls(
            name=dataset.resource_label,
            url=dataset.download_url,
            provider=dataset.provider_label,
            country=country,
            subdivision=subdivision,
        )

    @classmethod
    def from_dict(cls, d: JsonObject) -> Self:
        return cls(
            name=require_str(d, "name"),
            url=require_str(d, "url"),
            provider=require_str(d, "provider"),
            country=require_str(d, "country"),
            subdivision=optional_str(d, "subdivision"),
        )

    @property
    @override
    def filename(self) -> str:
        # WFS URLs have a meaningless path segment; derive filename from outputFormat.
        parsed = urlparse(self.url)
        fmt = parse_qs(parsed.query).get("outputFormat", [""])[0]
        if fmt:
            return f"source.{fmt.split('/')[-1].lower()}"
        path_name = parsed.path.split("/")[-1]
        return path_name if path_name else "source"

    def resolve_url(self) -> str:
        return self.url

    def resolve_version(self, context: Mapping[str, str]) -> str:
        return context["ds"]

    @override
    def plan(self, run_date: datetime.date) -> CollectPlan:
        return self._download_plan(self.url, date_version(run_date))


class HttpHeadProbeConfig(HttpSource):
    """HEAD-probe resource: version from Last-Modified header."""

    url = None

    def __init__(
        self,
        name: str,
        provider: str,
        country: str,
        download_url: str,
        subdivision: Optional[str] = None,
    ) -> None:
        self.name = name
        self.provider = provider
        self.country = country
        self.download_url = download_url
        self.subdivision = subdivision

    @classmethod
    @override
    def from_dataset(cls, dataset: Dataset) -> Self:
        country, subdivision = _coverage_ids(dataset)
        return cls(
            name=dataset.resource_label,
            provider=dataset.provider_label,
            country=country,
            download_url=dataset.download_url,
            subdivision=subdivision,
        )

    @property
    @override
    def filename(self) -> str:
        path_name = urlparse(self.download_url).path.split("/")[-1]
        return path_name if path_name else "source"

    def _resolve(self, run_date: datetime.date | None = None) -> tuple[str, str]:
        """Return the URL and version; ``run_date`` (default today) is the fallback version."""
        resp = requests.head(self.download_url, timeout=30, allow_redirects=True)
        resp.raise_for_status()
        last_modified = resp.headers.get("Last-Modified", "")
        version = (
            parse_http_last_modified_version(last_modified)
            if last_modified
            else date_version(run_date or datetime.date.today())
        )
        return self.download_url, version

    @override
    def plan(self, run_date: datetime.date) -> CollectPlan:
        url, version = self._resolve(run_date)
        return self._download_plan(url, version)
