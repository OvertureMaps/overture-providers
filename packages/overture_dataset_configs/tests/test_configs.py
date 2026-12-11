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


def test_foursquare_ingestion_config():
    ds = Dataset.from_name("foursquare", "foursquare")
    assert ds.ingestion["max_source_age_years"] == 2.0
    assert ds.ingestion["quality_scorecard"] == {
        "threshold": 3,
        "rules": [
            {"name": "no_locality", "points": 1},
            {"name": "no_freeform_address", "points": 2},
            {"name": "no_postcode", "points": 1},
            {"name": "no_phone", "points": 2},
        ],
    }
    excluded = ds.ingestion["excluded_categories"]
    assert len(excluded) == 120
    assert len(set(excluded)) == 120
    assert all(isinstance(cat, str) and cat and cat == cat.strip() for cat in excluded)


# The delivery.method values consistent with each data_download.type.
METHODS_BY_DOWNLOAD_TYPE = {
    "s3": {"bucket"},
    "http": {"api", "file_download"},
    "hf": {"file_download"},
}


def test_delivery_method_matches_data_download():
    mismatched = []
    for path in FILES:
        for ds in Dataset.all_from_file(path):
            method = ds.delivery.method if ds.delivery is not None else None
            download = ds.collection.data_download
            download_type = download.type if download is not None else None
            if method is not None and download_type is not None:
                if method not in METHODS_BY_DOWNLOAD_TYPE[download_type]:
                    mismatched.append((ds.dataset_id, download_type, method))
    assert mismatched == []
