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
)
from overture_dataset_configs.dataset import Dataset


class OAResourceConfig:
    """One OpenAddresses source, collected from the OpenAddresses batch service.

    Args:
        source: OpenAddresses source path, starting with the country code.
        batch_api: Base URL of the batch API.
        batch_bucket: Bucket holding the batch output.
        label: Resource label.
        handler: Handler name, carried through for the consumer.
        subdivision_code: Subdivision part of the ISO 3166-2 code, such as
            ``NY``.
        address_level_fields: Fields that make up the address levels.
        dataset: Human-readable resource name.
    """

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
        """Build a config from a JSON object keyed by the constructor arguments."""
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
        """Upper-cased first segment of ``source``."""
        return self.source.split("/")[0].upper()

    @property
    def subdivision_code(self) -> Optional[str]:
        """Subdivision code given at construction, if any."""
        return self._subdivision_code


def _coverage_ids(dataset: Dataset) -> tuple[str, str | None]:
    """The first coverage area's ISO 3166-1 country and optional ISO 3166-2 subdivision."""
    area = dataset.coverage.areas[0]
    return area.iso_3166_1, area.iso_3166_2


def _path_filename(url: str) -> str:
    path_name = urlparse(url).path.split("/")[-1]
    return path_name if path_name else "source"


def _wfs_filename(url: str) -> str:
    # WFS URLs have a meaningless path segment; derive filename from outputFormat.
    parsed = urlparse(url)
    fmt = parse_qs(parsed.query).get("outputFormat", [""])[0]
    if fmt:
        return f"source.{fmt.split('/')[-1].lower()}"
    return _path_filename(url)


class HttpResourceConfig(HttpSource):
    """A file at a fixed URL, versioned by the run date.

    Args:
        name: Resource label.
        url: Download URL.
        provider: Provider label.
        country: ISO 3166-1 code of the first coverage area.
        subdivision: ISO 3166-2 code of the first coverage area, if any.
    """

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

    @override
    def _default_filename(self) -> str:
        return _wfs_filename(self.url)

    @classmethod
    def from_dict(cls, d: JsonObject) -> Self:
        """Build a config from a JSON object keyed by the constructor arguments."""
        return cls(
            name=require_str(d, "name"),
            url=require_str(d, "url"),
            provider=require_str(d, "provider"),
            country=require_str(d, "country"),
            subdivision=optional_str(d, "subdivision"),
        )

    def resolve_url(self) -> str:
        """Return the fixed download URL."""
        return self.url

    def resolve_version(self, context: Mapping[str, str]) -> str:
        """Return the run's ``ds`` value from *context*, unchanged."""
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

    @override
    def _default_filename(self) -> str:
        return _path_filename(self.download_url)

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
