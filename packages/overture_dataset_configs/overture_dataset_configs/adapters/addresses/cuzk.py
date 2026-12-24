"""ČÚZK (Czechia): monthly files probed backwards from the month before the run date."""

from __future__ import annotations

import datetime
from collections.abc import Mapping

import requests
from overture_core.versioning import parse_http_last_modified_version
from typing_extensions import Self, override

from overture_dataset_configs.adapters.addresses._versioning import date_version
from overture_dataset_configs.adapters.addresses.base import (
    CollectPlan,
    HttpSource,
)
from overture_dataset_configs.dataset import Dataset

_CZ_URL_TEMPLATE = "https://vdp.cuzk.gov.cz/vymenny_format/csv/{date}_OB_ADR_csv.zip"


class CZResourceConfig(HttpSource):
    """The ČÚZK monthly address CSV archive.

    Args:
        url_template: Download URL with a ``{date}`` placeholder, filled with a
            month-end date as ``YYYYMMDD``.
    """

    name = "cuzk"
    provider = "cuzk"
    country = "CZ"
    url = None

    def __init__(self, url_template: str = _CZ_URL_TEMPLATE) -> None:
        self.url_template = url_template

    @classmethod
    @override
    def from_dataset(cls, dataset: Dataset) -> Self:
        dd = dataset.collection.data_download
        url = dd.url + dd.endpoint if dd is not None else ""
        return cls(url_template=url or _CZ_URL_TEMPLATE)

    def _resolve(self, run_date: datetime.date | None = None) -> tuple[str, str]:
        """Return the URL and version of the newest file published by ``run_date``.

        ``run_date`` defaults to today.
        """
        as_of = run_date or datetime.date.today()
        candidate = as_of.replace(day=1) - datetime.timedelta(days=1)
        for _ in range(3):
            url = self.url_template.format(date=date_version(candidate))
            resp = requests.head(url, timeout=10)
            if resp.status_code == 200:
                last_modified = resp.headers.get("Last-Modified", "")
                version = (
                    parse_http_last_modified_version(last_modified)
                    if last_modified
                    else date_version(candidate)
                )
                # A file modified after the run date wasn't published as of then.
                if version <= date_version(as_of):
                    return url, version
            # ČÚZK answers 404 for a month not yet published; anything else is a
            # failure to retry, not a reason to fall back to an older file.
            elif resp.status_code != 404:
                resp.raise_for_status()
                raise RuntimeError(
                    f"ČÚZK: unexpected HTTP {resp.status_code} for {url}"
                )
            candidate = candidate.replace(day=1) - datetime.timedelta(days=1)
        raise RuntimeError(
            f"ČÚZK: no file published in the 3 months before {as_of.isoformat()}"
        )

    def resolve_url(self) -> str:
        """Return the URL of the newest file published as of today."""
        url, _ = self._resolve()
        return url

    def resolve_version(self, _context: Mapping[str, str]) -> str:
        """Return the version of the newest file published as of today.

        The run context is ignored.
        """
        _, version = self._resolve()
        return version

    @override
    def plan(self, run_date: datetime.date) -> CollectPlan:
        url, version = self._resolve(run_date)
        return self._download_plan(url, version)
