"""Tests for the dataset-config provenance helpers."""

import json

import pytest

from overture_dataset_configs import provider_names
from overture_dataset_configs.dataset import DATASETS_DIR, Dataset
from overture_dataset_configs.provenance import provenance_resolver, provenance_sections


def _resources():
    for provider in provider_names():
        for ds in Dataset.all_from_file(DATASETS_DIR / f"{provider}.json"):
            yield provider, ds.resource_label


def _core_1x_provenance_sections(dataset, version=""):
    """overture-core 1.x ``provenance_sections`` (bb8db76), kept as the spec."""
    resource = dataset.resource_data
    if version:
        resource["version"] = version
    return {"provider": dataset.provider_data, "resource": resource}


class TestProvenanceSections:
    def test_returns_provider_and_resource(self, datasets_dir):
        ds = Dataset.from_name("acme", "planet", datasets_dir)
        assert provenance_sections(ds) == {
            "provider": ds.provider_data,
            "resource": ds.resource_data,
        }

    def test_does_not_alias_the_dataset(self, datasets_dir):
        ds = Dataset.from_name("acme", "planet", datasets_dir)
        provenance_sections(ds)["resource"]["version"] = "7"
        assert "version" not in ds.resource_data

    @pytest.mark.parametrize(("provider", "resource"), list(_resources()))
    def test_matches_core_1x_for_packaged_configs(self, provider, resource):
        ds = Dataset.from_name(provider, resource)
        assert provenance_sections(ds) == _core_1x_provenance_sections(ds)

    def test_packaged_configs_are_covered(self):
        assert len(list(_resources())) > 0


class TestProvenanceResolver:
    def test_resolves_from_given_directory(self, datasets_dir):
        resolve = provenance_resolver(datasets_dir)
        ds = Dataset.from_name("globex", "places", datasets_dir)
        assert resolve("globex", "places") == provenance_sections(ds)

    def test_defaults_to_packaged_configs(self):
        provider = provider_names()[0]
        resource = next(r for p, r in _resources() if p == provider)
        resolved = provenance_resolver()(provider, resource)
        assert resolved == provenance_sections(Dataset.from_name(provider, resource))

    def test_equals_the_documented_lambda(self, datasets_dir):
        expected = lambda p, r: provenance_sections(  # noqa: E731
            Dataset.from_name(p, r, datasets_dir)
        )
        assert provenance_resolver(datasets_dir)("acme", "coastlines") == expected(
            "acme", "coastlines"
        )

    def test_unknown_provider_raises(self, datasets_dir):
        with pytest.raises(FileNotFoundError):
            provenance_resolver(datasets_dir)("nope", "planet")

    def test_unknown_resource_raises(self, datasets_dir):
        with pytest.raises(KeyError):
            provenance_resolver(datasets_dir)("acme", "nope")

    def test_result_is_json_serializable(self, datasets_dir):
        json.dumps(provenance_resolver(datasets_dir)("acme", "planet"))
