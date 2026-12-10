"""Dataset definition loader for pipeline configuration.

A *dataset* represents a specific data resource from a provider.  The
provider together with the resource uniquely identifies a dataset (e.g.
``osm`` / ``planet``).  Each dataset may have multiple *snapshots* --
versioned deliveries of that data that are processed through three
pipelines:

1. **Collection** -- fetch data from the provider and stage it.
2. **Ingestion** -- transform/normalise the collected data.
3. **Matching** -- apply entity-matching rules against other datasets.

Dataset definitions are stored as JSON files named ``<provider_label>.json``
under a datasets directory, by default the configs shipped in this package
(``DATASETS_DIR``).  Each JSON file contains a
``provider`` section, optional ``themes`` and ``delivery`` defaults and a
``resources`` array.
Every resource entry carries its own ``collection``, ``ingestion``, and
``matching`` sections, and may set ``themes`` (or ``collection.delivery``) to
replace the file-level value.

``Dataset`` validates a file against the strict models in
``overture_dataset_configs.schema`` on load and exposes their sections as typed
pydantic models.

Usage
-----
::

    from overture_dataset_configs.dataset import Dataset

    ds = Dataset.from_name("osm", "planet")

    collection = ds.collection  # schema.Collection
    ingestion_cfg = ds.ingestion
    matching_cfg = ds.matching

    print(ds.dataset_id)       # "osm_planet"
    print(ds.provider_name)    # "OpenStreetMap"
    print(ds.themes)           # ["base", "buildings", "divisions", "transportation"]
    print(ds.delivery)         # Delivery(method="bucket", direction="pull", ...)

    places = Dataset.for_theme("places")  # every resource feeding places
"""

from __future__ import annotations

import json
import logging
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any

from typing_extensions import override

from overture_dataset_configs import _DATASETS
from overture_dataset_configs.schema import (
    THEMES,
    Collection,
    Coverage,
    DatasetFile,
    Delivery,
    License,
    Provider,
    RefreshSchedule,
    Resource,
    Theme,
    UrlPair,
)

log = logging.getLogger(__name__)

# The packaged configs as a filesystem path, for callers that pass a directory.
# The loaders below read the packaged configs through ``importlib.resources``
# when no directory is given, so they also work when the package is imported
# from a zip (as Glue ships pure-Python dependencies).
DATASETS_DIR = Path(__file__).parent / "datasets"


def _datasets_dir(datasets_dir: str | Path | None) -> Path | Traversable:
    """*datasets_dir* as a ``Path``, or the packaged configs when it is ``None``."""
    return _DATASETS if datasets_dir is None else Path(datasets_dir)


def _read_file(path: Path | Traversable) -> DatasetFile:
    """Parse and validate a dataset file; raises ``pydantic.ValidationError``."""
    return DatasetFile.model_validate(json.loads(path.read_text(encoding="utf-8")))


class Dataset:
    """Dataset definition loaded from a provider JSON file for a specific resource.

    Parameters
    ----------
    provider : Provider
        The ``provider`` section of the JSON file.
    resource : Resource
        The matched entry from the ``resources`` array.
    dataset_id : str
        Identifier derived from ``<provider_label>_<resource>``.
    dataset_themes : list[Theme] | None
        The file-level ``themes``, used when the resource sets none.
    dataset_delivery : Delivery | None
        The file-level ``delivery``, used when the resource's ``collection``
        sets none.
    """

    def __init__(
        self,
        provider: Provider,
        resource: Resource,
        dataset_id: str,
        dataset_themes: list[Theme] | None = None,
        dataset_delivery: Delivery | None = None,
    ) -> None:
        self._provider = provider
        self._resource = resource
        self._dataset_id = dataset_id
        self._dataset_themes: list[Theme] = list(dataset_themes or [])
        self._dataset_delivery = dataset_delivery

    @classmethod
    def _from_file_model(cls, data: DatasetFile, resource: Resource) -> Dataset:
        return cls(
            data.provider,
            resource,
            dataset_id=f"{data.provider.label}_{resource.label}",
            dataset_themes=data.themes,
            dataset_delivery=data.delivery,
        )

    # ------------------------------------------------------------------
    # Factory methods
    # ------------------------------------------------------------------

    @classmethod
    def from_name(
        cls,
        provider_label: str,
        resource: str,
        datasets_dir: str | Path | None = None,
    ) -> Dataset:
        """Load a dataset by provider label and resource label.

        Looks for ``<provider_label>.json`` inside *datasets_dir* and finds
        the resource entry whose ``label`` matches *resource*.

        Parameters
        ----------
        provider_label : str
            Provider file stem, e.g. ``"osm"``.
        resource : str
            Resource label within the provider, e.g. ``"planet"``.
        datasets_dir : str | Path | None
            Directory containing the provider JSON files. Defaults to the
            configs shipped in this package.

        Returns
        -------
        Dataset

        Raises
        ------
        FileNotFoundError
            If the JSON file does not exist.
        KeyError
            If the resource is not found in the provider's resources.
        """
        path = _datasets_dir(datasets_dir) / f"{provider_label}.json"
        return cls._from_config(path, resource)

    @classmethod
    def from_file(
        cls,
        path: str | Path,
        resource: str | None = None,
    ) -> Dataset:
        """Load a dataset from an arbitrary JSON file path.

        Parameters
        ----------
        path : str | Path
            Absolute or relative path to the provider JSON file.
        resource : str | None
            Resource name to select.  When ``None`` and there is exactly
            one resource in the file, that resource is used automatically.

        Returns
        -------
        Dataset

        Raises
        ------
        FileNotFoundError
            If the JSON file does not exist.
        KeyError
            If the resource is not found.
        ValueError
            If *resource* is ``None`` and the file contains multiple
            resources.
        """
        return cls._from_config(Path(path), resource)

    @classmethod
    def _from_config(cls, path: Path | Traversable, resource: str | None) -> Dataset:
        if not path.is_file():
            raise FileNotFoundError(f"Dataset file not found: {path}")

        data = _read_file(path)
        selected = cls._resolve_resource(data.resources, resource, path)
        dataset = cls._from_file_model(data, selected)
        log.info("Loaded dataset '%s' from %s", dataset.dataset_id, path)
        return dataset

    @staticmethod
    def _resolve_resource(
        resources: list[Resource],
        resource: str | None,
        path: Path | Traversable,
    ) -> Resource:
        """Find and return the matching resource entry by label."""
        if resource is not None:
            for entry in resources:
                if entry.label == resource:
                    return entry
            available = [r.label for r in resources]
            raise KeyError(
                f"Resource '{resource}' not found in {path}. Available: {available}"
            )
        if len(resources) == 1:
            return resources[0]
        if not resources:
            raise ValueError(f"No resources defined in {path}")
        available = [r.label for r in resources]
        raise ValueError(f"Multiple resources in {path}; specify one of: {available}")

    @classmethod
    def path_for(
        cls, provider_label: str, datasets_dir: str | Path | None = None
    ) -> Path:
        """Return the filesystem path to the JSON config file for *provider_label*.

        Parameters
        ----------
        provider_label : str
            Provider file stem, e.g. ``"open_addresses"`` or ``"nad"``.
        datasets_dir : str | Path | None
            Directory containing the provider JSON files. Defaults to
            ``DATASETS_DIR``.

        Returns
        -------
        Path
        """
        return Path(datasets_dir or DATASETS_DIR) / f"{provider_label}.json"

    @classmethod
    def all_from_file(cls, path: str | Path) -> list[Dataset]:
        """Load *all* resource datasets from a provider JSON file.

        Parameters
        ----------
        path : str | Path
            Path to the provider JSON file.

        Returns
        -------
        list[Dataset]
        """
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Dataset file not found: {path}")

        data = _read_file(path)
        return [cls._from_file_model(data, res) for res in data.resources]

    @classmethod
    def for_theme(
        cls, theme: str, datasets_dir: str | Path | None = None
    ) -> list[Dataset]:
        """Load every resource dataset that feeds *theme*.

        Scans all ``*.json`` provider files in *datasets_dir* and keeps the
        resources whose resolved ``themes`` include *theme*.

        Parameters
        ----------
        theme : str
            Overture theme, e.g. ``"places"``. See ``schema.THEMES``.
        datasets_dir : str | Path | None
            Directory containing the provider JSON files. Defaults to the
            configs shipped in this package.

        Returns
        -------
        list[Dataset]
            Sorted by provider file name, then by resource order in the file.

        Raises
        ------
        ValueError
            If *theme* is not a known Overture theme.
        FileNotFoundError
            If the datasets directory does not exist.
        """
        if theme not in THEMES:
            raise ValueError(f"Unknown theme '{theme}'. Expected one of: {THEMES}")
        directory = _datasets_dir(datasets_dir)
        if not directory.is_dir():
            raise FileNotFoundError(f"Datasets directory not found: {directory}")
        paths = sorted(
            (p for p in directory.iterdir() if p.name.endswith(".json")),
            key=lambda p: p.name,
        )
        datasets = (
            cls._from_file_model(data, res)
            for data in map(_read_file, paths)
            for res in data.resources
        )
        return [ds for ds in datasets if theme in ds.themes]

    # ------------------------------------------------------------------
    # Identity properties
    # ------------------------------------------------------------------

    @property
    def provider(self) -> Provider:
        """The provider section (label, name, url)."""
        return self._provider

    @property
    def resource(self) -> Resource:
        """The resource section, with its ``collection``, ``ingestion`` and ``matching``."""
        return self._resource

    @property
    def provider_data(self) -> dict[str, Any]:
        """The provider section as a new dict holding only the keys the file set."""
        return self._provider.model_dump(exclude_unset=True)

    @property
    def resource_data(self) -> dict[str, Any]:
        """The resource section as a new dict holding only the keys the file set."""
        return self._resource.model_dump(exclude_unset=True)

    @property
    def dataset_id(self) -> str:
        """Unique identifier: ``<provider_label>_<resource>``."""
        return self._dataset_id

    @property
    def provider_label(self) -> str:
        """Short provider label used in file naming (e.g. ``"osm"``)."""
        return self._provider.label

    @property
    def provider_name(self) -> str:
        """Human-readable provider name (e.g. ``"OpenStreetMap"``)."""
        return self._provider.name

    @property
    def provider_url(self) -> UrlPair:
        """Provider URLs (primary and archive)."""
        return self._provider.url

    @property
    def resource_label(self) -> str:
        """Resource label (snake_case) within the provider (e.g. ``"planet"``)."""
        return self._resource.label

    @property
    def resource_name(self) -> str:
        """Human-readable resource name (e.g. ``"Microsoft ML Buildings"``)."""
        return self._resource.name

    @property
    def themes(self) -> list[Theme]:
        """Overture themes this dataset feeds (e.g. ``["buildings"]``).

        The resource's own ``themes`` if set, otherwise the file-level
        ``themes``, otherwise ``[]``.
        """
        themes = self._resource.themes
        return list(self._dataset_themes if themes is None else themes)

    # ------------------------------------------------------------------
    # Pipeline section accessors
    # ------------------------------------------------------------------

    @property
    def collection(self) -> Collection:
        """Collection pipeline configuration.

        Contains data location, download info, license, coverage,
        refresh schedule, and any notes relevant to fetching data
        from the provider.
        """
        return self._resource.collection

    @property
    def ingestion(self) -> dict[str, Any]:
        """Ingestion pipeline configuration (free-form)."""
        return self._resource.ingestion

    @property
    def matching(self) -> dict[str, Any]:
        """Matching pipeline configuration (free-form)."""
        return self._resource.matching

    # ------------------------------------------------------------------
    # Convenience accessors for common collection fields
    # ------------------------------------------------------------------

    @property
    def license(self) -> License | None:
        """License information from the collection section."""
        return self.collection.license

    @property
    def license_type(self) -> str | None:
        """SPDX license identifier (e.g. ``"ODbL-1.0"``).

        ``""`` when there is no license or its ``type`` is omitted; ``None``
        when the file sets ``"type": null`` explicitly.
        """
        license_ = self.collection.license
        if license_ is None or "type" not in license_.model_fields_set:
            return ""
        return license_.type

    @property
    def coverage(self) -> Coverage:
        """Geographic coverage from the collection section."""
        return self.collection.coverage

    @property
    def data_location(self) -> UrlPair:
        """Data location URLs from the collection section."""
        return self.collection.data_location

    @property
    def refresh_schedule(self) -> RefreshSchedule | None:
        """Refresh schedule from the collection section."""
        return self.collection.refresh_schedule

    @property
    def delivery(self) -> Delivery | None:
        """How raw data reaches Overture (method, direction, auth, trigger, formats).

        The resource's ``collection.delivery`` if set, otherwise the
        file-level ``delivery``, otherwise ``None``. A resource's value replaces
        the file-level one whole; fields are not merged.
        """
        delivery = self.collection.delivery
        resolved = self._dataset_delivery if delivery is None else delivery
        return None if resolved is None else resolved.model_copy(deep=True)

    @property
    def download_url(self) -> str:
        """Full download URL (``url`` + ``endpoint``) from ``collection.data_download``."""
        dd = self.collection.data_download
        if dd is None:
            raise ValueError(f"No data_download entry for dataset '{self._dataset_id}'")
        return dd.url + dd.endpoint

    @property
    def download_region(self) -> str | None:
        """AWS region of the ``s3`` download bucket, or None if unspecified."""
        dd = self.collection.data_download
        return dd.region if dd is not None else None

    # ------------------------------------------------------------------
    # Dunder methods
    # ------------------------------------------------------------------

    @override
    def __repr__(self) -> str:
        return f"Dataset(id={self._dataset_id!r}, provider={self.provider_name!r}, resource={self.resource_label!r})"

    @override
    def __str__(self) -> str:
        return self._dataset_id
