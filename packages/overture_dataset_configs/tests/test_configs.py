from pathlib import Path

import pytest
from overture_dataset_configs import (
    load_config,
    load_license_policy,
    provider_names,
)
from overture_dataset_configs.dataset import Dataset
from overture_dataset_configs.license_policy import load_policy
from overture_dataset_configs.schema import THEMES, validate_all, validate_file

DATASETS = Path(__file__).parent.parent / "overture_dataset_configs" / "datasets"
FILES = sorted(DATASETS.glob("*.json"))

# Resources that intentionally feed no theme.
UNTAGGED = {"osm_planet_history"}


def test_configs_present():
    assert FILES


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_config_is_valid(path):
    validate_file(path)


def test_provider_labels_unique():
    assert validate_all(FILES) == []


def test_provider_names_match_files():
    assert provider_names() == [p.stem for p in FILES]


def test_load_config_by_provider_name():
    for name in provider_names():
        assert load_config(name)["provider"]["label"] == name


@pytest.mark.parametrize("name", ["nope", "../pyproject", "a\\b"])
def test_load_config_unknown(name):
    with pytest.raises(KeyError):
        load_config(name)


def test_themes_match_license_policy():
    assert set(THEMES) == set(load_license_policy())


def test_resource_licenses_allowed_for_their_themes():
    policy = load_policy()
    disallowed = [
        (ds.dataset_id, theme, ds.license_type)
        for path in FILES
        for ds in Dataset.all_from_file(path)
        for theme in ds.themes
        if not policy.is_allowed(theme, ds.license_type)
    ]
    assert disallowed == []


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_theme_values_are_known(path):
    config = load_config(path.stem)
    declared = [config.get("themes") or []]
    declared += [r.get("themes") or [] for r in config["resources"]]
    for themes in declared:
        assert set(themes) <= set(THEMES), themes
        assert len(themes) == len(set(themes)), themes


def test_every_resource_resolves_to_a_theme():
    untagged = {
        ds.dataset_id
        for path in FILES
        for ds in Dataset.all_from_file(path)
        if not ds.themes
    }
    assert untagged == UNTAGGED


def test_natural_earth_disputed_areas():
    from overture_dataset_configs.dataset import Dataset
    from overture_dataset_configs.license_policy import load_policy

    ds = Dataset.from_name("natural_earth", "admin_0_disputed_areas_10m")
    assert ds.dataset_id == "natural_earth_admin_0_disputed_areas_10m"
    assert ds.license_type == "LicenseRef-Public-Domain-Natural-Earth"
    assert ds.download_url == (
        "https://naturalearth.s3.amazonaws.com/10m_cultural/"
        "ne_10m_admin_0_disputed_areas.zip"
    )
    assert load_policy().is_allowed("divisions", ds.license_type)
