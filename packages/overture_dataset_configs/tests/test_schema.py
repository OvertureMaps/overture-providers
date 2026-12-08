"""Validate the pydantic dataset config schema.

This module has no baked-in default directory to scan (see
``overture_dataset_configs.schema``'s module docstring), so there is no
"validate every repository config file" test here -- that belongs to whichever
repository owns the actual config files and calls `validate_all()` with an
explicit file list.
"""

import json
from typing import Any

import pytest

from overture_dataset_configs.schema import (
    DATA_FORMATS,
    DELIVERY_AUTHS,
    DELIVERY_DIRECTIONS,
    DELIVERY_METHODS,
    DELIVERY_TRIGGERS,
    FREQUENCIES,
    FREQUENCY_INTERVAL_DAYS,
    THEMES,
    DataDownload,
    Delivery,
    RefreshSchedule,
    main,
    max_age_days_for,
    validate_all,
    validate_file,
)


def _valid_doc() -> dict[str, Any]:
    """A minimal document exercising every optional section, kept valid."""
    return {
        "provider": {
            "label": "acme",
            "name": "Acme",
            "url": {"primary": "https://example.com/", "archive": ""},
        },
        "resources": [
            {
                "label": "widgets",
                "name": "Widgets",
                "collection": {
                    "data_location": {"primary": "", "archive": ""},
                    "data_download": {
                        "type": "http",
                        "url": "https://example.com/data.zip",
                        "endpoint": "",
                    },
                    "delivery": {
                        "method": "file_download",
                        "direction": "pull",
                        "auth": "none",
                        "trigger": "scheduled",
                        "formats": ["csv", "geojson"],
                    },
                    "license": {
                        "url": {"primary": "", "archive": ""},
                        "type": "CC-BY-4.0",
                        "requires_attribution": True,
                        "text": "",
                        "attribution": "© Acme",
                    },
                    "coverage": {
                        "areas": [{"iso_3166_1": "US", "iso_3166_2": "US-NY"}],
                        "description": "",
                    },
                    "refresh_schedule": {
                        "frequency": "Monthly",
                        "source": "",
                        "type": "manual",
                        "month": [1, 6],
                    },
                    "known_issues": "",
                    "notes": "",
                    "api": {"url": "https://example.com/api"},
                    "extras": {"key": "value"},
                },
                "ingestion": {},
                "matching": {},
            }
        ],
    }


def _write(tmp_path, doc, name="acme.json"):
    path = tmp_path / name
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def _set(*path_and_value):
    """Mutator that sets doc[p0][p1]... = value."""
    *path, value = path_and_value

    def mutate(doc):
        target = doc
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return mutate


def _del(*path):
    """Mutator that deletes doc[p0][p1]...[pN]."""

    def mutate(doc):
        target = doc
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]

    return mutate


def _col(*path_and_value):
    """Shortcut for _set inside resources[0].collection."""
    return _set("resources", 0, "collection", *path_and_value)


def _dup_resource(doc):
    doc["resources"].append(json.loads(json.dumps(doc["resources"][0])))


# ── negative fixtures ────────────────────────────────────────────────────────


def test_baseline_doc_is_valid(tmp_path):
    """Guards the fixture the invalid cases mutate from."""
    validate_file(_write(tmp_path, _valid_doc()))


INVALID_CASES = [
    # label / name rules
    pytest.param(
        _set("provider", "label", "Acme"),
        r"provider\.label",
        id="provider-label-uppercase",
    ),
    pytest.param(
        _set("provider", "label", "acme-corp"),
        r"provider\.label",
        id="provider-label-hyphen",
    ),
    pytest.param(
        _set("provider", "name", ""), r"provider\.name", id="provider-name-empty"
    ),
    pytest.param(
        _set("resources", 0, "collection", "license", "type", ""),
        r"license\.type",
        id="license-type-empty",
    ),
    pytest.param(
        _set("provider", "name", 123), r"provider\.name", id="provider-name-wrong-type"
    ),
    pytest.param(
        _set("provider", "url", "https://example.com/"),
        r"provider\.url",
        id="provider-url-wrong-type",
    ),
    pytest.param(
        _set("resources", 0, "label", "Widgets!"), "label", id="resource-label-pattern"
    ),
    pytest.param(_set("resources", 0, "name", ""), "name", id="resource-name-empty"),
    # top-level structure
    pytest.param(_set("resources", []), "resources", id="resources-empty"),
    pytest.param(_set("resources", {}), "resources", id="resources-wrong-type"),
    pytest.param(_set("surprise", 1), "surprise", id="unknown-key-top-level"),
    pytest.param(
        _set("resources", 0, "surprise", 1), "surprise", id="unknown-key-resource"
    ),
    pytest.param(_col("surprise", 1), "surprise", id="unknown-key-collection"),
    pytest.param(
        _dup_resource, "duplicate resource labels", id="duplicate-resource-labels"
    ),
    pytest.param(
        _set("resources", 0, "ingestion", ""), "ingestion", id="ingestion-wrong-type"
    ),
    # ISO patterns
    pytest.param(
        _col("coverage", "areas", 0, "iso_3166_1", "us"),
        "iso_3166_1",
        id="iso1-lowercase",
    ),
    pytest.param(
        _col("coverage", "areas", 0, "iso_3166_1", "USA"),
        "iso_3166_1",
        id="iso1-alpha3",
    ),
    pytest.param(
        _col("coverage", "areas", 0, "iso_3166_1", "global"),
        "iso_3166_1",
        id="iso1-global-lowercase",
    ),
    pytest.param(
        _col("coverage", "areas", 0, "iso_3166_2", "USNY"),
        "iso_3166_2",
        id="iso2-no-hyphen",
    ),
    pytest.param(
        _col("coverage", "areas", 0, "iso_3166_2", "us-ny"),
        "iso_3166_2",
        id="iso2-lowercase",
    ),
    pytest.param(
        _col("coverage", "areas", 0, "iso_3166_2", "US-ABCD"),
        "iso_3166_2",
        id="iso2-suffix-too-long",
    ),
    pytest.param(
        _col(
            "coverage",
            "areas",
            0,
            "division_id",
            "A4C73B33-CE85-45AC-99E5-44ABE35B6732",
        ),
        "division_id",
        id="division-id-uppercase",
    ),
    pytest.param(
        _col("coverage", "areas", 0, "division_id", "a4c73b33ce8545ac99e544abe35b6732"),
        "division_id",
        id="division-id-no-hyphens",
    ),
    pytest.param(_col("coverage", "areas", []), "areas", id="coverage-areas-empty"),
    pytest.param(_col("coverage", "US"), "coverage", id="coverage-wrong-type"),
    # license rules
    pytest.param(
        _col("license", "attribution", ""),
        "attribution must be non-empty",
        id="attribution-missing-when-required",
    ),
    pytest.param(
        _col("license", "requires_attribution", "true"),
        "requires_attribution",
        id="requires-attribution-wrong-type",
    ),
    # refresh_schedule enums and month bounds
    pytest.param(
        _col("refresh_schedule", "frequency", "Hourly"),
        "frequency",
        id="frequency-not-in-enum",
    ),
    pytest.param(
        _col("refresh_schedule", "frequency", 5), "frequency", id="frequency-wrong-type"
    ),
    pytest.param(
        _col("refresh_schedule", "frequency", "biweekly"),
        "frequency",
        id="frequency-wrong-case",
    ),
    pytest.param(
        _col("refresh_schedule", "frequency", "Bi-weekly"),
        "frequency",
        id="frequency-hyphenated-biweekly",
    ),
    pytest.param(
        _col("refresh_schedule", "type", "automatic"),
        "type",
        id="refresh-type-not-in-enum",
    ),
    pytest.param(
        _col("refresh_schedule", "month", [0]), "month", id="month-below-range"
    ),
    pytest.param(
        _col("refresh_schedule", "month", [13]), "month", id="month-above-range"
    ),
    pytest.param(
        _col("refresh_schedule", "month", ["1"]), "month", id="month-wrong-type"
    ),
    # data_download rules
    pytest.param(
        _col("data_download", ["https://example.com/data.zip"]),
        "data_download",
        id="data-download-legacy-list",
    ),
    pytest.param(
        _col("data_download", "https://example.com/data.zip"),
        "data_download",
        id="data-download-wrong-type",
    ),
    pytest.param(
        _col("data_download", "type", "ftp"), "type", id="data-download-bad-type"
    ),
    pytest.param(_col("data_download", "url", ""), "url", id="data-download-url-empty"),
    pytest.param(
        _del("resources", 0, "collection", "data_download", "url"),
        "url",
        id="data-download-url-missing",
    ),
    pytest.param(
        _col("data_download", "type", "s3"),
        "url scheme does not match type",
        id="data-download-scheme-mismatch",
    ),
    # api / extras
    pytest.param(_col("api", "url", ""), "url", id="api-url-empty"),
    pytest.param(_col("api", "https://example.com/api"), "api", id="api-wrong-type"),
    pytest.param(_col("extras", {"key": 1}), "extras", id="extras-non-string-value"),
    pytest.param(_col("notes", 1), "notes", id="notes-wrong-type"),
    # themes, at file and resource level
    pytest.param(_set("themes", ["roads"]), r"themes\.0", id="themes-unknown-value"),
    pytest.param(_set("themes", ["Places"]), r"themes\.0", id="themes-wrong-case"),
    pytest.param(
        _set("themes", ["places", "base", "places"]),
        r"duplicate themes: \['places'\]",
        id="themes-duplicate",
    ),
    pytest.param(_set("themes", []), "themes", id="themes-empty"),
    pytest.param(_set("themes", "places"), "themes", id="themes-not-a-list"),
    pytest.param(
        _set("resources", 0, "themes", ["roads"]),
        r"resources\.0\.themes\.0",
        id="resource-themes-unknown-value",
    ),
    pytest.param(
        _set("resources", 0, "themes", ["base", "base"]),
        "duplicate themes",
        id="resource-themes-duplicate",
    ),
    pytest.param(
        _set("resources", 0, "themes", []),
        r"resources\.0\.themes",
        id="resource-themes-empty",
    ),
    # delivery, at resource and file level
    pytest.param(
        _col("delivery", "method", "ftp"), r"delivery\.method", id="delivery-method"
    ),
    pytest.param(
        _col("delivery", "direction", "both"),
        r"delivery\.direction",
        id="delivery-direction",
    ),
    pytest.param(
        _col("delivery", "auth", "partnership"), r"delivery\.auth", id="delivery-auth"
    ),
    pytest.param(
        _col("delivery", "trigger", "data_arrival"),
        r"delivery\.trigger",
        id="delivery-trigger",
    ),
    pytest.param(
        _col("delivery", "formats", ["CSV"]),
        r"delivery\.formats\.0",
        id="delivery-format-wrong-case",
    ),
    pytest.param(
        _col("delivery", "formats", ["csv", "csv"]),
        r"duplicate formats: \['csv'\]",
        id="delivery-formats-duplicate",
    ),
    pytest.param(
        _col("delivery", "formats", []),
        r"delivery\.formats",
        id="delivery-formats-empty",
    ),
    pytest.param(
        _col("delivery", "formats", "csv"),
        r"delivery\.formats",
        id="delivery-formats-not-a-list",
    ),
    pytest.param(
        _col("delivery", "endpoint", "https://example.com/"),
        r"delivery\.endpoint",
        id="delivery-unknown-key",
    ),
    pytest.param(
        _col("delivery", {}),
        "delivery must set at least one field",
        id="delivery-empty",
    ),
    pytest.param(
        _col("delivery", {"method": None}),
        "delivery must set at least one field",
        id="delivery-all-null",
    ),
    pytest.param(_set("delivery", {}), "delivery must set", id="file-delivery-empty"),
    pytest.param(
        _set("delivery", {"auth": "login"}), r"delivery\.auth", id="file-delivery-auth"
    ),
]


@pytest.mark.parametrize("mutate, match", INVALID_CASES)
def test_rejects_invalid_documents(tmp_path, mutate, match):
    doc = _valid_doc()
    mutate(doc)
    with pytest.raises(ValueError, match=match):
        validate_file(_write(tmp_path, doc))


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(_col("license", "type", None), id="license-type-null"),
        pytest.param(
            _del("resources", 0, "collection", "license", "type"),
            id="license-type-missing",
        ),
    ],
)
def test_accepts_license_without_type(tmp_path, mutate):
    doc = _valid_doc()
    mutate(doc)
    validate_file(_write(tmp_path, doc))


def test_themes_optional_at_both_levels(tmp_path):
    parsed = validate_file(_write(tmp_path, _valid_doc()))
    assert parsed.themes is None
    assert parsed.resources[0].themes is None


@pytest.mark.parametrize(
    "file_themes, resource_themes",
    [
        pytest.param(["buildings"], None, id="file-only"),
        pytest.param(None, ["places", "divisions"], id="resource-only"),
        pytest.param(["buildings"], ["base", "transportation"], id="both-levels"),
        pytest.param(list(THEMES), list(THEMES), id="every-theme"),
    ],
)
def test_accepts_themes(tmp_path, file_themes, resource_themes):
    doc = _valid_doc()
    if file_themes is not None:
        doc["themes"] = file_themes
    if resource_themes is not None:
        doc["resources"][0]["themes"] = resource_themes
    parsed = validate_file(_write(tmp_path, doc))
    assert parsed.themes == file_themes
    assert parsed.resources[0].themes == resource_themes


def test_rejects_data_download_scheme_mismatch_direct():
    with pytest.raises(ValueError, match="url scheme does not match type"):
        DataDownload(type="s3", url="https://example.com/data.zip")


def test_delivery_optional_at_both_levels(tmp_path):
    doc = _valid_doc()
    del doc["resources"][0]["collection"]["delivery"]
    parsed = validate_file(_write(tmp_path, doc))
    assert parsed.delivery is None
    assert parsed.resources[0].collection.delivery is None


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"trigger": "manual"}, id="single-field"),
        pytest.param(
            {
                "method": "bucket",
                "direction": "push",
                "auth": "iam",
                "trigger": "scheduled",
                "formats": ["parquet"],
            },
            id="every-field",
        ),
    ],
)
def test_accepts_delivery_at_both_levels(tmp_path, fields):
    doc = _valid_doc()
    doc["delivery"] = fields
    doc["resources"][0]["collection"]["delivery"] = fields
    parsed = validate_file(_write(tmp_path, doc))
    assert parsed.delivery is not None
    assert parsed.delivery.model_dump(exclude_none=True) == fields
    assert parsed.resources[0].collection.delivery == Delivery(**fields)


@pytest.mark.parametrize(
    "field, values",
    [
        ("method", DELIVERY_METHODS),
        ("direction", DELIVERY_DIRECTIONS),
        ("auth", DELIVERY_AUTHS),
        ("trigger", DELIVERY_TRIGGERS),
    ],
)
def test_accepts_every_delivery_value(field, values):
    for value in values:
        assert getattr(Delivery(**{field: value}), field) == value


def test_accepts_every_format():
    assert Delivery(formats=list(DATA_FORMATS)).formats == list(DATA_FORMATS)


@pytest.mark.parametrize("frequency", FREQUENCIES)
def test_accepts_every_frequency(frequency):
    assert RefreshSchedule(frequency=frequency).frequency == frequency


def test_every_regular_frequency_has_interval():
    non_regular = {"", "None", "Infrequent"}
    assert set(FREQUENCY_INTERVAL_DAYS) == set(FREQUENCIES) - non_regular


@pytest.mark.parametrize(
    "frequency, expected_interval, expected_max_age",
    [
        ("Daily", 1, 8),
        ("Weekly", 7, 14),
        ("Biweekly", 14, 21),
        ("Monthly", 31, 39),
        ("Quarterly", 92, 115),
        ("Semi-annually", 183, 229),
        ("Annually", 366, 458),
        ("", None, None),
        ("None", None, None),
        ("Infrequent", None, None),
    ],
)
def test_refresh_schedule_interval_and_max_age_days(
    frequency, expected_interval, expected_max_age
):
    schedule = RefreshSchedule(frequency=frequency)
    assert schedule.interval_days == expected_interval
    assert schedule.max_age_days == expected_max_age
    assert max_age_days_for(frequency) == expected_max_age


@pytest.mark.parametrize("frequency", [None, "Hourly"])
def test_max_age_days_for_returns_none_for_missing_or_unknown(frequency):
    assert max_age_days_for(frequency) is None


def test_delivery_unset_fields_default_to_none():
    delivery = Delivery(trigger="manual")
    assert (delivery.method, delivery.direction, delivery.auth) == (None, None, None)
    assert delivery.formats is None


def test_accepts_s3_region():
    dd = DataDownload(type="s3", url="s3://acme/planet/", region="eu-central-1")
    assert dd.region == "eu-central-1"


def test_region_defaults_to_none():
    assert DataDownload(type="s3", url="s3://acme/planet/").region is None


@pytest.mark.parametrize("region", ["", "US_WEST_2", "us-west", "mars-north-1"])
def test_rejects_unknown_region(region):
    with pytest.raises(ValueError, match="unknown S3 region.*upgrade botocore"):
        DataDownload(type="s3", url="s3://acme/planet/", region=region)


def test_rejects_region_on_non_s3():
    with pytest.raises(ValueError, match="region is only valid"):
        DataDownload(type="http", url="https://example.com/", region="us-west-2")


# ── file-level rules ─────────────────────────────────────────────────────────


def test_rejects_provider_label_stem_mismatch(tmp_path):
    with pytest.raises(ValueError, match="must match file stem"):
        validate_file(_write(tmp_path, _valid_doc(), name="acme_corp.json"))


def test_rejects_non_snake_case_filename(tmp_path):
    with pytest.raises(ValueError, match="must be snake_case"):
        validate_file(_write(tmp_path, _valid_doc(), name="Acme-Corp.json"))


def test_rejects_invalid_json(tmp_path):
    bad = tmp_path / "acme.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        validate_file(bad)


def test_rejects_missing_file(tmp_path):
    with pytest.raises(ValueError, match="could not read"):
        validate_file(tmp_path / "acme.json")


def test_validate_all_reports_missing_file_as_error(tmp_path):
    missing = tmp_path / "acme.json"
    errors = validate_all([missing])
    assert len(errors) == 1
    assert errors[0][0] == missing
    assert "could not read" in str(errors[0][1])


def test_rejects_duplicate_provider_labels_across_files(tmp_path):
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    first = _write(dir_a, _valid_doc())
    second = _write(dir_b, _valid_doc())
    errors = validate_all([first, second])
    assert len(errors) == 1
    assert errors[0][0] == second
    assert "already used by" in str(errors[0][1])


def test_validate_all_no_errors_for_single_valid_file(tmp_path):
    path = _write(tmp_path, _valid_doc())
    assert validate_all([path]) == []


# ── CLI entrypoint ───────────────────────────────────────────────────────────


class TestMain:
    def test_no_args_prints_usage_and_returns_2(self, capsys):
        assert main([]) == 2
        assert "usage" in capsys.readouterr().err

    def test_valid_files_return_0(self, tmp_path, capsys):
        path = _write(tmp_path, _valid_doc())
        assert main([str(path)]) == 0
        assert "1/1" in capsys.readouterr().out

    def test_invalid_file_returns_1_and_prints_failure(self, tmp_path, capsys):
        doc = _valid_doc()
        doc["surprise"] = 1
        path = _write(tmp_path, doc)
        assert main([str(path)]) == 1
        captured = capsys.readouterr()
        assert "FAIL" in captured.err
        assert "0/1" in captured.out
