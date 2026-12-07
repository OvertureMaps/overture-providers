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

``Dataset`` loads a file permissively for runtime use: missing sections
default to ``{}``. See ``overture_dataset_configs.schema`` for a strict
pydantic validator over that same JSON shape.

Usage
-----
::

    from overture_dataset_configs.dataset import Dataset

    ds = Dataset.from_name("osm", "planet")

    collection_cfg = ds.collection
    ingestion_cfg  = ds.ingestion
    matching_cfg   = ds.matching

    print(ds.dataset_id)       # "osm_planet"
    print(ds.provider_name)    # "OpenStreetMap"
    print(ds.themes)           # ["base", "buildings", "divisions", "transportation"]
    print(ds.delivery)         # {"method": "bucket", "direction": "pull", ...}

    places = Dataset.for_theme("places")  # every resource feeding places
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import Any

from typing_extensions import override

from overture_dataset_configs._json import (
    optional_object,
    optional_str,
    optional_str_dict,
    require_str,
)
from overture_dataset_configs.schema import THEMES

log = logging.getLogger(__name__)

DATASETS_DIR = Path(__file__).parent / "datasets"


class Dataset:
    """Dataset definition loaded from a provider JSON file for a specific resource.

    Parameters
    ----------
    provider_data : dict[str, Any]
        The ``provider`` section of the JSON file.
    resource_data : dict[str, Any]
        The matched entry from the ``resources`` array.
    dataset_id : str
        Identifier derived from ``<provider_label>_<resource>``.
    dataset_themes : list[str] | None
        The file-level ``themes``, used when the resource sets none.
    dataset_delivery : dict[str, Any] | None
        The file-level ``delivery``, used when the resource's ``collection``
        sets none.
    """

    def __init__(
        self,
        provider_data: dict[str, Any],
        resource_data: dict[str, Any],
        dataset_id: str,
        dataset_themes: list[str] | None = None,
        dataset_delivery: dict[str, Any] | None = None,
    ) -> None:
        self._provider = provider_data
        self._resource_data = resource_data
        self._dataset_id = dataset_id
        self._dataset_themes = list(dataset_themes or [])
        self._dataset_delivery = dict(dataset_delivery or {})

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
            Directory containing the provider JSON files. Defaults to
            ``DATASETS_DIR``, the configs shipped in this package.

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
        path = cls.path_for(provider_label, datasets_dir)
        return cls.from_file(path, resource=resource)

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
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Dataset file not found: {path}")

        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)

        provider_data = data["provider"]
        resources = data.get("resources", [])

        resource_data = cls._resolve_resource(resources, resource, path)
        dataset_id = f"{provider_data['label']}_{resource_data['label']}"
        log.info("Loaded dataset '%s' from %s", dataset_id, path)
        return cls(
            provider_data,
            resource_data,
            dataset_id=dataset_id,
            dataset_themes=data.get("themes"),
            dataset_delivery=data.get("delivery"),
        )

    @staticmethod
    def _resolve_resource(
        resources: list[dict[str, Any]],
        resource: str | None,
        path: Path,
    ) -> dict[str, Any]:
        """Find and return the matching resource entry by label."""
        if resource is not None:
            for entry in resources:
                if entry["label"] == resource:
                    return entry
            available = [r["label"] for r in resources]
            raise KeyError(
                f"Resource '{resource}' not found in {path}. Available: {available}"
            )
        if len(resources) == 1:
            return resources[0]
        if not resources:
            raise ValueError(f"No resources defined in {path}")
        available = [r["label"] for r in resources]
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

        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)

        provider_data = data["provider"]
        return [
            cls(
                provider_data,
                res,
                dataset_id=f"{provider_data['label']}_{res['label']}",
                dataset_themes=data.get("themes"),
                dataset_delivery=data.get("delivery"),
            )
            for res in data.get("resources", [])
        ]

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
            Directory containing the provider JSON files. Defaults to
            ``DATASETS_DIR``.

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
        directory = Path(datasets_dir or DATASETS_DIR)
        if not directory.is_dir():
            raise FileNotFoundError(f"Datasets directory not found: {directory}")
        return [
            ds
            for path in sorted(directory.glob("*.json"))
            for ds in cls.all_from_file(path)
            if theme in ds.themes
        ]

    # ------------------------------------------------------------------
    # Identity properties
    # ------------------------------------------------------------------

    @property
    def provider_data(self) -> dict[str, Any]:
        """Full provider data dict (label, name, url)."""
        return dict(self._provider)

    @property
    def resource_data(self) -> dict[str, Any]:
        """Full resource data dict (label, name, collection, etc.)."""
        return dict(self._resource_data)

    @property
    def dataset_id(self) -> str:
        """Unique identifier: ``<provider_label>_<resource>``."""
        return self._dataset_id

    @property
    def provider_label(self) -> str:
        """Short provider label used in file naming (e.g. ``"osm"``)."""
        return require_str(self._provider, "label")

    @property
    def provider_name(self) -> str:
        """Human-readable provider name (e.g. ``"OpenStreetMap"``)."""
        return require_str(self._provider, "name")

    @property
    def provider_url(self) -> dict[str, str]:
        """Provider URLs (primary and archive)."""
        return optional_str_dict(self._provider, "url")

    @property
    def resource_label(self) -> str:
        """Resource label (snake_case) within the provider (e.g. ``"planet"``)."""
        return require_str(self._resource_data, "label")

    @property
    def resource_name(self) -> str:
        """Human-readable resource name (e.g. ``"Microsoft ML Buildings"``)."""
        return require_str(self._resource_data, "name")

    @property
    def themes(self) -> list[str]:
        """Overture themes this dataset feeds (e.g. ``["buildings"]``).

        The resource's own ``themes`` if set, otherwise the file-level
        ``themes``, otherwise ``[]``.
        """
        themes = self._resource_data.get("themes")
        return list(self._dataset_themes if themes is None else themes)

    # ------------------------------------------------------------------
    # Pipeline section accessors
    # ------------------------------------------------------------------

    @property
    def collection(self) -> dict[str, Any]:
        """Collection pipeline configuration.

        Contains data location, download info, license, coverage,
        refresh schedule, and any notes relevant to fetching data
        from the provider.
        """
        return self._resource_data.get("collection", {})

    @property
    def ingestion(self) -> dict[str, Any]:
        """Ingestion pipeline configuration.

        Contains transformation and normalisation rules applied after
        collection.  May be empty for datasets that have not yet
        defined ingestion steps.
        """
        return self._resource_data.get("ingestion", {})

    @property
    def matching(self) -> dict[str, Any]:
        """Matching pipeline configuration.

        Contains entity-matching rules and parameters used when
        reconciling this dataset against other datasets.  May be
        empty for datasets without special matching logic.
        """
        return self._resource_data.get("matching", {})

    # ------------------------------------------------------------------
    # Convenience accessors for common collection fields
    # ------------------------------------------------------------------

    @property
    def license(self) -> dict[str, Any]:
        """License information from the collection section."""
        return self.collection.get("license", {})

    @property
    def license_type(self) -> str:
        """SPDX license identifier (e.g. ``"ODbL-1.0"``)."""
        return optional_str(self.license, "type") or ""

    @property
    def coverage(self) -> dict[str, Any]:
        """Geographic coverage from the collection section."""
        return self.collection.get("coverage", {})

    @property
    def data_location(self) -> dict[str, str]:
        """Data location URLs from the collection section."""
        return optional_str_dict(self.collection, "data_location")

    @property
    def refresh_schedule(self) -> dict[str, str]:
        """Refresh schedule from the collection section."""
        return optional_str_dict(self.collection, "refresh_schedule")

    @property
    def delivery(self) -> dict[str, Any]:
        """How raw data reaches Overture (method, direction, auth, trigger, formats).

        The resource's ``collection.delivery`` if set, otherwise the
        file-level ``delivery``, otherwise ``{}``. A resource's value replaces
        the file-level one whole; fields are not merged.
        """
        delivery = self.collection.get("delivery")
        return copy.deepcopy(self._dataset_delivery if delivery is None else delivery)

    @property
    def download_url(self) -> str:
        """Full download URL (``url`` + ``endpoint``) from ``collection.data_download``."""
        dd = optional_object(self.collection, "data_download")
        if not dd:
            raise ValueError(f"No data_download entry for dataset '{self._dataset_id}'")
        return require_str(dd, "url") + (optional_str(dd, "endpoint") or "")

    @property
    def download_region(self) -> str | None:
        """AWS region of the ``s3`` download bucket, or None if unspecified."""
        return optional_str(optional_object(self.collection, "data_download"), "region")

    # ------------------------------------------------------------------
    # Dunder methods
    # ------------------------------------------------------------------

    @override
    def __repr__(self) -> str:
        return f"Dataset(id={self._dataset_id!r}, provider={self.provider_name!r}, resource={self.resource_label!r})"

    @override
    def __str__(self) -> str:
        return self._dataset_id
