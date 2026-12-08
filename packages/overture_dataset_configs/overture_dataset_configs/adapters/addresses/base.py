"""The interface every HTTP address source adapter implements."""

from __future__ import annotations

import datetime
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal, Optional

from typing_extensions import Self

from overture_dataset_configs.dataset import Dataset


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
    _filename: str | None = None

    def _default_filename(self) -> str:
        """The filename when none was assigned; subclasses derive it from their URL."""
        return "source"

    @property
    def filename(self) -> str:
        """Name of the downloaded file when the URL is not a ZIP archive.

        Subclasses may assign it on an instance or shadow it with a class attribute.
        """
        return (
            self._filename if self._filename is not None else self._default_filename()
        )

    @filename.setter
    def filename(self, value: str) -> None:
        self._filename = value

    @classmethod
    def from_dataset(cls, dataset: Dataset) -> Self:
        """Build this source from a dataset config.

        Sources registered in ``loaders`` override this; a subclass that only
        implements ``plan`` can still be instantiated directly.
        """
        raise NotImplementedError(f"{cls.__name__} does not build from a dataset")

    @abstractmethod
    def plan(self, run_date: datetime.date) -> CollectPlan:
        """Resolve the URL and version to collect for a run on ``run_date``."""

    def _download_plan(self, url: str, version: str) -> CollectPlan:
        # ZIP archives land as source.zip and are extracted at ingest time.
        filename = "source.zip" if url.lower().endswith(".zip") else self.filename
        return CollectPlan("http_download", version, filename, url=url)
