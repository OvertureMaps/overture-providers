"""Tests for the Dataset class.

See ``test_schema.py`` for the strict pydantic validator's tests.
"""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from config_factory import EMPTY_URLS, license_ as _license
from config_factory import resource as _resource
from config_factory import write_dataset as _write
from overture_dataset_configs.dataset import DATASETS_DIR, Dataset

# ── Fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture()
def single_resource_file(tmp_path):
    """A single-resource dataset JSON file."""
    return _write(
        tmp_path,
        "acme",
        [
            _resource(
                "widgets",
                {
                    "license": _license("MIT"),
                    "data_location": {"primary": "s3://acme/widgets", "archive": ""},
                },
                ingestion={"format": "parquet"},
                matching={"strategy": "exact"},
            )
        ],
    )


@pytest.fixture()
def multi_resource_file(tmp_path):
    """A two-resource dataset JSON file."""
    return _write(
        tmp_path,
        "globex",
        [
            _resource("buildings"),
            _resource(
                "roads",
                {"license": _license("ODbL-1.0")},
                ingestion={"format": "geojson"},
            ),
        ],
    )


@pytest.fixture()
def empty_resources_file(tmp_path):
    """A dataset JSON file with no resources, written without validation."""
    path = tmp_path / "empty.json"
    path.write_text(
        json.dumps(
            {
                "provider": {"label": "empty", "name": "Empty", "url": EMPTY_URLS},
                "resources": [],
            }
        ),
        encoding="utf-8",
    )
    return path


# ── from_file: single resource ──────────────────────────────────────────────


class TestFromFileSingleResource:
    def test_loads_by_name(self, single_resource_file):
        ds = Dataset.from_file(single_resource_file, resource="widgets")
        assert ds.dataset_id == "acme_widgets"
        assert ds.provider_label == "acme"
        assert ds.provider_name == "Acme"
        assert ds.resource_label == "widgets"
        assert ds.resource_name == "Widgets"

    def test_auto_selects_when_only_one(self, single_resource_file):
        ds = Dataset.from_file(single_resource_file)
        assert ds.resource_label == "widgets"

    def test_pipeline_sections(self, single_resource_file):
        ds = Dataset.from_file(single_resource_file, resource="widgets")
        assert ds.license_type == "MIT"
        assert ds.ingestion["format"] == "parquet"
        assert ds.matching["strategy"] == "exact"

    def test_collection_sections_are_typed_models(self, single_resource_file):
        ds = Dataset.from_file(single_resource_file, resource="widgets")
        assert ds.collection.data_location.primary == "s3://acme/widgets"
        assert ds.data_location == ds.collection.data_location
        assert ds.coverage.areas[0].iso_3166_1 == "GLOBAL"
        assert ds.license is not None
        assert ds.refresh_schedule is None

    def test_repr_and_str(self, single_resource_file):
        ds = Dataset.from_file(single_resource_file, resource="widgets")
        assert "acme_widgets" in repr(ds)
        assert str(ds) == "acme_widgets"

    def test_provider_url(self, single_resource_file):
        ds = Dataset.from_file(single_resource_file, resource="widgets")
        assert ds.provider_url.primary == ""

    def test_provider_data_and_resource_data_hold_only_set_keys(
        self, single_resource_file
    ):
        ds = Dataset.from_file(single_resource_file, resource="widgets")
        assert ds.provider_data == {
            "label": "acme",
            "name": "Acme",
            "url": {"primary": "", "archive": ""},
        }
        assert ds.resource_data["label"] == "widgets"
        assert "themes" not in ds.resource_data
        assert "api" not in ds.resource_data["collection"]

    def test_provider_data_and_resource_data_are_new_dicts(self, single_resource_file):
        ds = Dataset.from_file(single_resource_file, resource="widgets")
        ds.resource_data["version"] = "1"
        ds.provider_data["label"] = "changed"
        assert "version" not in ds.resource_data
        assert ds.provider_label == "acme"

    def test_invalid_config_raises(self, tmp_path):
        path = _write(tmp_path, "bare", [{"label": "r", "name": "R"}])
        with pytest.raises(ValidationError):
            Dataset.from_file(path)


# ── from_file: multi resource ───────────────────────────────────────────────


class TestFromFileMultiResource:
    def test_loads_specific_resource(self, multi_resource_file):
        ds = Dataset.from_file(multi_resource_file, resource="roads")
        assert ds.dataset_id == "globex_roads"
        assert ds.resource_label == "roads"

    def test_requires_resource_name(self, multi_resource_file):
        with pytest.raises(ValueError, match="Multiple resources"):
            Dataset.from_file(multi_resource_file)

    def test_resource_not_found_raises(self, multi_resource_file):
        with pytest.raises(KeyError, match="nosuch"):
            Dataset.from_file(multi_resource_file, resource="nosuch")


# ── Error cases ──────────────────────────────────────────────────────────────


class TestErrors:
    def test_file_not_found(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            Dataset.from_file(tmp_path / "nonexistent.json")

    def test_empty_resources_is_invalid(self, empty_resources_file):
        with pytest.raises(ValidationError):
            Dataset.from_file(empty_resources_file)

    def test_missing_license_type_is_empty(self, tmp_path):
        ds = Dataset.from_file(_write(tmp_path, "bare", [_resource("r")]))
        assert ds.license is None
        assert ds.license_type == ""
        assert ds.ingestion == {}
        assert ds.matching == {}

    def test_explicit_null_license_type_is_preserved(self, tmp_path):
        path = _write(
            tmp_path, "nulltype", [_resource("r", {"license": _license(None)})]
        )
        assert Dataset.from_file(path).license_type is None


# ── download_url ─────────────────────────────────────────────────────────────


def _download(**fields: Any) -> dict[str, Any]:
    return {"data_download": fields}


class TestDownloadUrl:
    def test_concatenates_url_and_endpoint(self, tmp_path):
        path = _write(
            tmp_path,
            "acme",
            [
                _resource(
                    "widgets",
                    _download(type="http", url="https://example.com/", endpoint="a/b/"),
                )
            ],
        )
        assert Dataset.from_file(path).download_url == "https://example.com/a/b/"

    def test_url_without_endpoint(self, tmp_path):
        path = _write(
            tmp_path,
            "acme",
            [_resource("widgets", _download(type="http", url="https://example.com/a"))],
        )
        assert Dataset.from_file(path).download_url == "https://example.com/a"

    def test_raises_when_missing(self, single_resource_file):
        ds = Dataset.from_file(single_resource_file)
        with pytest.raises(ValueError, match="No data_download"):
            _ = ds.download_url

    def test_download_region(self, tmp_path):
        path = _write(
            tmp_path,
            "acme",
            [
                _resource(
                    "widgets",
                    _download(type="s3", url="s3://acme/", region="eu-central-1"),
                )
            ],
        )
        assert Dataset.from_file(path).download_region == "eu-central-1"

    def test_download_region_none_when_unset(self, single_resource_file):
        assert Dataset.from_file(single_resource_file).download_region is None


# ── from_name / path_for ─────────────────────────────────────────────────────


class TestFromName:
    def test_delegates_to_from_file(self, single_resource_file):
        """from_name builds a path under the given datasets_dir and calls from_file."""
        ds = Dataset.from_name(
            "acme", "widgets", datasets_dir=single_resource_file.parent
        )
        assert ds.dataset_id == "acme_widgets"

    def test_missing_provider_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            Dataset.from_name("nonexistent", "x", datasets_dir=tmp_path)

    def test_path_for_joins_datasets_dir_and_label(self, tmp_path):
        assert Dataset.path_for("acme", tmp_path) == tmp_path / "acme.json"

    def test_path_for_accepts_str_datasets_dir(self, tmp_path):
        assert Dataset.path_for("acme", str(tmp_path)) == tmp_path / "acme.json"


# ── all_from_file ────────────────────────────────────────────────────────────


class TestAllFromFile:
    def test_returns_all_resources(self, multi_resource_file):
        datasets = Dataset.all_from_file(multi_resource_file)
        assert len(datasets) == 2
        labels = {ds.resource_label for ds in datasets}
        assert labels == {"buildings", "roads"}

    def test_file_not_found(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            Dataset.all_from_file(tmp_path / "missing.json")


class TestPackagedDatasets:
    def test_from_name_defaults_to_packaged_dir(self):
        ds = Dataset.from_name("us_dot", "nad")
        assert ds.dataset_id == "us_dot_nad"

    def test_path_for_defaults_to_packaged_dir(self):
        assert Dataset.path_for("osm") == DATASETS_DIR / "osm.json"
        assert Dataset.path_for("osm").is_file()

    @pytest.mark.parametrize(
        "path", sorted(DATASETS_DIR.glob("*.json")), ids=lambda p: p.stem
    )
    def test_provenance_dicts_match_the_file(self, path):
        """provider_data and resource_data feed bundle metadata; they must equal the JSON."""
        raw = json.loads(path.read_text(encoding="utf-8"))
        for ds, raw_resource in zip(
            Dataset.all_from_file(path), raw["resources"], strict=True
        ):
            assert ds.provider_data == raw["provider"]
            assert ds.resource_data == raw_resource

    def test_refresh_schedule_keeps_list_valued_month(self):
        (ds,) = Dataset.all_from_file(Dataset.path_for("pdok"))
        assert ds.refresh_schedule is not None
        assert ds.refresh_schedule.month == []


# ── themes ───────────────────────────────────────────────────────────────────


@pytest.fixture()
def themed_file(tmp_path):
    """File-level themes, with one resource overriding and one inheriting."""
    return _write(
        tmp_path,
        "initech",
        [
            _resource("inherits"),
            _resource("overrides", themes=["base", "divisions"]),
        ],
        themes=["buildings"],
    )


class TestThemes:
    def test_inherits_file_level(self, themed_file):
        assert Dataset.from_file(themed_file, resource="inherits").themes == [
            "buildings"
        ]

    def test_resource_overrides_file_level(self, themed_file):
        assert Dataset.from_file(themed_file, resource="overrides").themes == [
            "base",
            "divisions",
        ]

    def test_resource_only(self, tmp_path):
        path = _write(
            tmp_path,
            "globex",
            [_resource("roads", themes=["transportation"]), _resource("buildings")],
        )
        assert Dataset.from_file(path, "roads").themes == ["transportation"]
        assert Dataset.from_file(path, "buildings").themes == []

    def test_defaults_to_empty(self, single_resource_file):
        assert Dataset.from_file(single_resource_file).themes == []

    def test_all_from_file_resolves_each_resource(self, themed_file):
        resolved = {
            ds.resource_label: ds.themes for ds in Dataset.all_from_file(themed_file)
        }
        assert resolved == {
            "inherits": ["buildings"],
            "overrides": ["base", "divisions"],
        }

    def test_themes_returns_a_copy(self, themed_file):
        ds = Dataset.from_file(themed_file, resource="overrides")
        ds.themes.append("places")
        assert ds.themes == ["base", "divisions"]


class TestForTheme:
    def test_filters_by_resolved_themes(self, themed_file, single_resource_file):
        directory = themed_file.parent
        assert single_resource_file.parent == directory
        ids = [ds.dataset_id for ds in Dataset.for_theme("buildings", directory)]
        assert ids == ["initech_inherits"]
        ids = [ds.dataset_id for ds in Dataset.for_theme("divisions", directory)]
        assert ids == ["initech_overrides"]
        assert Dataset.for_theme("places", directory) == []

    def test_unknown_theme_raises(self, tmp_path):
        with pytest.raises(ValueError, match="Unknown theme 'roads'"):
            Dataset.for_theme("roads", tmp_path)

    def test_missing_directory_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="Datasets directory not found"):
            Dataset.for_theme("places", tmp_path / "missing")

    def test_defaults_to_packaged_dir(self):
        ids = {ds.dataset_id for ds in Dataset.for_theme("transportation")}
        assert {"tomtom_orbis", "osm_planet", "us_dot_hpms"} <= ids
        assert "us_dot_nad" not in ids

    @pytest.mark.parametrize(
        "provider, resource, themes",
        [
            ("osm", "planet", ["base", "buildings", "divisions", "transportation"]),
            ("osm", "coastlines", ["base"]),
            ("osm", "planet_history", []),
            ("microsoft", "ml_buildings", ["buildings"]),
            ("microsoft", "maps_entity_variant_names", ["divisions"]),
            ("microsoft", "microsoft", ["places"]),
            ("us_dot", "nad", ["addresses"]),
            ("google", "open_buildings", ["buildings"]),
        ],
    )
    def test_packaged_resolution(self, provider, resource, themes):
        assert Dataset.from_name(provider, resource).themes == themes


# ── delivery ─────────────────────────────────────────────────────────────────


@pytest.fixture()
def delivery_file(tmp_path):
    """File-level delivery, with one resource overriding and one inheriting."""
    return _write(
        tmp_path,
        "hooli",
        [
            _resource("inherits"),
            _resource("overrides", {"delivery": {"trigger": "manual"}}),
        ],
        delivery={"method": "bucket", "direction": "pull", "auth": "iam"},
    )


class TestDelivery:
    def test_inherits_file_level(self, delivery_file):
        delivery = Dataset.from_file(delivery_file, resource="inherits").delivery
        assert delivery is not None
        assert delivery.model_dump(exclude_none=True) == {
            "method": "bucket",
            "direction": "pull",
            "auth": "iam",
        }

    def test_resource_replaces_file_level_whole(self, delivery_file):
        delivery = Dataset.from_file(delivery_file, resource="overrides").delivery
        assert delivery is not None
        assert delivery.model_dump(exclude_none=True) == {"trigger": "manual"}

    def test_all_from_file_resolves_each_resource(self, delivery_file):
        resolved = {
            ds.resource_label: ds.delivery
            for ds in Dataset.all_from_file(delivery_file)
        }
        assert resolved["inherits"] is not None
        assert resolved["inherits"].method == "bucket"
        assert resolved["overrides"] is not None
        assert resolved["overrides"].trigger == "manual"

    def test_none_when_unset(self, single_resource_file):
        assert Dataset.from_file(single_resource_file).delivery is None

    def test_returns_a_deep_copy(self, tmp_path):
        path = _write(
            tmp_path,
            "hooli",
            [
                _resource("first"),
                _resource("second"),
                _resource("overrides", {"delivery": {"formats": ["geojson"]}}),
            ],
            delivery={"method": "bucket", "auth": "iam", "formats": ["parquet"]},
        )

        first, second, overrides = Dataset.all_from_file(path)
        assert first.delivery is not None and first.delivery.formats is not None
        assert overrides.delivery is not None and overrides.delivery.formats is not None
        first.delivery.formats.append("csv")
        overrides.delivery.formats.append("csv")

        assert second.delivery is not None
        assert second.delivery.formats == ["parquet"]
        assert first.delivery.formats == ["parquet"]
        assert overrides.delivery.formats == ["geojson"]

    @pytest.mark.parametrize(
        "provider, resource, expected",
        [
            ("open_addresses", "at_countrywide", {"method": "bucket", "auth": "iam"}),
            ("meta", "meta", {"direction": "pull", "formats": ["parquet"]}),
            ("pinmeto", "pinmeto", {"direction": "push", "trigger": "scheduled"}),
            ("osm", "coastlines", {"method": "file_download", "auth": "none"}),
            ("tomtom", "orbis", {"auth": "api_key", "formats": ["osm_pbf"]}),
        ],
    )
    def test_packaged_resolution(self, provider, resource, expected):
        delivery = Dataset.from_name(provider, resource).delivery
        assert delivery is not None
        dumped = delivery.model_dump()
        assert {k: dumped[k] for k in expected} == expected
