from __future__ import annotations

from overture_dataset_configs.adapters.addresses.base import HttpSource, collection_of
from overture_dataset_configs.adapters.addresses.cuzk import CZResourceConfig
from overture_dataset_configs.adapters.addresses.gurs import SIResourceConfig
from overture_dataset_configs.adapters.addresses.strategies import (
    HttpHeadProbeConfig,
    HttpResourceConfig,
    OAResourceConfig,
    area_subdivision,
)
from overture_dataset_configs.adapters.addresses.us_dot_nad import SocrataResourceConfig
from overture_dataset_configs.dataset import Dataset

# Provider → loader class. A new address provider is one entry here, plus an
# HttpSource subclass when no shared strategy fits. Config JSON describes
# what/who/where; this registry owns how.
_OA_PROVIDER = "open_addresses"
_HTTP_LOADER_BY_PROVIDER: dict[str, type[HttpSource]] = {
    "byggoastofnun": HttpResourceConfig,
    "nyc_dcp": HttpResourceConfig,
    "us_census_bureau": HttpResourceConfig,
    "pdok": HttpHeadProbeConfig,
    "stadfangaskra": HttpHeadProbeConfig,
    "cuzk": CZResourceConfig,
    "gurs": SIResourceConfig,
}

# (provider, resource) → loader class, checked first. For providers that also
# publish non-address resources: us_dot's HPMS is not a Socrata download.
_HTTP_LOADER_BY_RESOURCE: dict[tuple[str, str], type[HttpSource]] = {
    ("us_dot", "nad"): SocrataResourceConfig,
}


def _http_loader_for(dataset: Dataset) -> type[HttpSource] | None:
    return _HTTP_LOADER_BY_RESOURCE.get(
        (dataset.provider_label, dataset.resource_label)
    ) or _HTTP_LOADER_BY_PROVIDER.get(dataset.provider_label)


def load_oa_resources(datasets: list[Dataset]) -> list[OAResourceConfig]:
    """Build OA per-source configs from flattened OA datasets.

    Reads all OA-specific fields from `collection.extras` — each resource
    declares its own batch_api / batch_bucket / oa_batch_source, so no
    provider-level assumption is baked in.
    """
    results = []
    for dataset in datasets:
        if dataset.provider_label != _OA_PROVIDER:
            continue
        collection = collection_of(dataset)
        extras = collection.get("extras") or {}
        # US subdivision comes from coverage.areas[0].iso_3166_2 (e.g. "US-NY" → "NY").
        # Non-US resources leave subdivision_code as None — no downstream consumer today.
        areas = collection.get("coverage", {}).get("areas", [])
        iso_3166_2 = area_subdivision(areas[0]) if areas else None
        subdivision_code = (
            iso_3166_2.split("-", 1)[1]
            if iso_3166_2 is not None and iso_3166_2.startswith("US-")
            else None
        )
        api = collection.get("api")
        if api is None:
            raise KeyError("api")
        results.append(
            OAResourceConfig.from_dict(
                {
                    "source": extras["oa_batch_source"],
                    "batch_api": api["url"],
                    "batch_bucket": extras["batch_bucket"],
                    "label": dataset.resource_label,
                    "subdivision_code": subdivision_code,
                    "dataset": dataset.resource_name,
                }
            )
        )
    return results


def load_http_resources(
    datasets: list[Dataset],
) -> list[HttpSource]:
    """Build HTTP resource configs from datasets, dispatching by provider and resource label."""
    return [
        loader.from_dataset(dataset)
        for dataset in datasets
        if (loader := _http_loader_for(dataset)) is not None
    ]
