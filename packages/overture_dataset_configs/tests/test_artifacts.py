"""Tests for the license and attribution artifacts.

The artifact tests are ported unchanged from overture-core 1.x
(``packages/overture_core/tests/test_artifacts.py`` at bb8db76).
"""

import json
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from overture_core import artifacts as core_artifacts
from overture_core.artifacts import MetadataArtifact
from overture_dataset_configs.artifacts import (
    AttributionArtifact,
    LicenseArtifact,
    register_artifacts,
    render_attribution_mdx,
)


SAMPLE_METADATA = {
    "theme_assemble_dag": {
        "status": "success",
        "inputs": [
            {
                "path": "s3://bucket/feeds/provider=esri/resource=buildings/version=2026-01-01/run=r1",
                "source_ingest_dag": {
                    "status": "success",
                    "inputs": [
                        {
                            "path": "s3://bucket/datasets/provider=esri/resource=buildings/version=2026-01-01/run=r1",
                            "provider": {
                                "label": "esri",
                                "name": "Esri",
                                "url": {"primary": "https://esri.com"},
                            },
                            "resource": {
                                "label": "community_maps_buildings",
                                "name": "Esri Community Maps",
                                "collection": {
                                    "license": {
                                        "type": "CC-BY-4.0",
                                        "url": {
                                            "primary": "https://creativecommons.org/licenses/by/4.0/"
                                        },
                                        "requires_attribution": True,
                                        "attribution": "Esri Community Maps contributors",
                                    },
                                    "coverage": {
                                        "description": "Global",
                                        "areas": [{"iso_3166_1": "GLOBAL"}],
                                    },
                                },
                            },
                        }
                    ],
                },
            },
            {
                "path": "s3://bucket/feeds/provider=osm/resource=buildings/version=2026-01-01/run=r1",
                "source_ingest_dag": {
                    "status": "success",
                    "inputs": [
                        {
                            "path": "s3://bucket/datasets/provider=osm/resource=buildings/version=2026-01-01/run=r1",
                            "provider": {
                                "label": "osm",
                                "name": "OpenStreetMap",
                                "url": {"primary": "https://openstreetmap.org"},
                            },
                            "resource": {
                                "label": "buildings",
                                "name": "OSM Buildings",
                                "collection": {
                                    "license": {
                                        "type": "ODbL-1.0",
                                        "url": {
                                            "primary": "https://opendatacommons.org/licenses/odbl/"
                                        },
                                        "requires_attribution": True,
                                        "attribution": "OpenStreetMap contributors",
                                    },
                                    "coverage": {
                                        "description": "Global",
                                        "areas": [{"iso_3166_1": "GLOBAL"}],
                                    },
                                },
                            },
                        }
                    ],
                },
            },
        ],
    }
}


class TestLicenseArtifact:
    @pytest.fixture()
    def s3_store(self, monkeypatch):
        """Replace boto3.client("s3") with an in-memory fake."""
        store: dict[tuple[str, str], bytes] = {}
        mock_client = MagicMock()

        def _put_object(Bucket, Key, Body, **_kwargs):
            store[(Bucket, Key)] = Body if isinstance(Body, bytes) else Body.encode()

        mock_client.put_object = MagicMock(side_effect=_put_object)
        monkeypatch.setattr(
            "overture_core.cloud.aws.object.boto3",
            MagicMock(client=MagicMock(return_value=mock_client)),
        )
        return store

    def test_extracts_two_licenses(self, s3_store):
        artifact = LicenseArtifact()
        artifact.generate(SAMPLE_METADATA, "s3://bucket/output")

        written = s3_store[("bucket", "output/license.json")]
        entries = json.loads(written)
        assert len(entries) == 2

        names = {e["provider_name"] for e in entries}
        assert names == {"Esri", "OpenStreetMap"}

    def test_extracts_license_fields(self, s3_store):
        artifact = LicenseArtifact()
        artifact.generate(SAMPLE_METADATA, "s3://bucket/output")

        entries = json.loads(s3_store[("bucket", "output/license.json")])
        esri = next(e for e in entries if e["provider_name"] == "Esri")

        assert esri["provider_label"] == "esri"
        assert esri["provider_url"] == "https://esri.com"
        assert esri["resource_name"] == "Esri Community Maps"
        assert esri["resource_label"] == "community_maps_buildings"
        assert esri["license_type"] == "CC-BY-4.0"
        assert esri["requires_attribution"] is True
        assert esri["attribution"] == "Esri Community Maps contributors"
        assert esri["coverage_description"] == "Global"
        assert esri["coverage_areas"] == ["GLOBAL"]

    def test_no_matches_writes_nothing(self, s3_store):
        artifact = LicenseArtifact()
        artifact.generate({"empty_dag": {"status": "success"}}, "s3://bucket/output")

        assert len(s3_store) == 0

    def test_handles_missing_optional_fields(self, s3_store):
        """Provider/resource present but no collection/license/coverage."""
        metadata = {
            "dag": {
                "inputs": [
                    {
                        "provider": {"label": "test", "name": "Test"},
                        "resource": {"label": "res", "name": "Test Resource"},
                    }
                ]
            }
        }
        artifact = LicenseArtifact()
        artifact.generate(metadata, "s3://bucket/out")

        entries = json.loads(s3_store[("bucket", "out/license.json")])
        assert len(entries) == 1
        assert entries[0]["license_type"] == ""
        assert entries[0]["license_url"] == ""
        assert entries[0]["requires_attribution"] is False
        assert entries[0]["coverage_areas"] == []
        assert entries[0]["themes"] == []

    def test_extracts_themes_from_ancestor_path(self, s3_store):
        """A theme= segment in an ancestor path is attached to the entry."""
        metadata = {
            "release_candidate_dag": {
                "inputs": [
                    {
                        "path": "s3://bucket/theme_promote/theme=places/run=r1",
                        "theme_assemble_dag": {
                            "inputs": [
                                {
                                    "provider": {"label": "p", "name": "P"},
                                    "resource": {"label": "r", "name": "R"},
                                }
                            ]
                        },
                    }
                ]
            }
        }
        LicenseArtifact().generate(metadata, "s3://bucket/out")
        entries = json.loads(s3_store[("bucket", "out/license.json")])
        assert entries[0]["themes"] == ["places"]

    def test_merges_themes_for_shared_provider_resource(self, s3_store):
        """Same provider+resource used by two themes produces one merged entry."""
        provider = {"label": "p", "name": "P"}
        resource = {"label": "r", "name": "R"}
        metadata = {
            "release_candidate_dag": {
                "inputs": [
                    {
                        "path": "s3://b/theme_promote/theme=places/run=r1",
                        "inner": {
                            "inputs": [{"provider": provider, "resource": resource}]
                        },
                    },
                    {
                        "path": "s3://b/theme_promote/theme=transportation/run=r1",
                        "inner": {
                            "inputs": [{"provider": provider, "resource": resource}]
                        },
                    },
                ]
            }
        }
        LicenseArtifact().generate(metadata, "s3://bucket/out")
        entries = json.loads(s3_store[("bucket", "out/license.json")])
        assert len(entries) == 1
        assert entries[0]["themes"] == ["places", "transportation"]

    def test_extracts_accessed_date_from_dag_completed_at(self, s3_store):
        metadata = {
            "theme_promote_dag": {
                "inputs": [
                    {
                        "path": "s3://b/datasets/provider=open_addresses/resource=us_ca/version=99999/run=r1",
                        "provider": {
                            "label": "open_addresses",
                            "name": "Open Addresses",
                        },
                        "resource": {
                            "label": "us_ca",
                            "name": "us/ca",
                            "version": "99999",
                        },
                        "dataset_addresses_collect_dag": {
                            "started_at": "2026-11-16T23:55:00+00:00",
                            "completed_at": "2026-11-17T00:05:00+00:00",
                            "status": "success",
                        },
                    }
                ]
            }
        }
        LicenseArtifact().generate(metadata, "s3://bucket/out")
        entries = json.loads(s3_store[("bucket", "out/license.json")])
        assert entries[0]["accessed"] == "2026-11-17"

    def test_prefers_nested_collect_dag_date_over_ingest_dag_date(self, s3_store):
        metadata = {
            "theme_promote_dag": {
                "inputs": [
                    {
                        "path": "s3://b/feeds/provider=open_addresses/resource=at_countrywide/version=947872/run=r1",
                        "provider": {
                            "label": "open_addresses",
                            "name": "Open Addresses",
                        },
                        "resource": {
                            "label": "at_countrywide",
                            "name": "at/countrywide",
                            "version": "947872",
                        },
                        "dataset_addresses_ingest_dag": {
                            "completed_at": "2026-12-08T17:35:07+00:00",
                            "inputs": [
                                {
                                    "dataset_addresses_collect_dag": {
                                        "completed_at": "2026-11-02T10:05:25+00:00",
                                    }
                                }
                            ],
                        },
                    },
                    {
                        "path": "s3://b/feeds/provider=ibge/resource=ibge/version=2024-10-13/run=r1",
                        "provider": {"label": "ibge", "name": "IBGE"},
                        "resource": {
                            "label": "ibge",
                            "name": "IBGE",
                            "version": "2024-10-13",
                        },
                        "dataset_addresses_ingest_dag": {
                            "completed_at": "2026-12-08T17:35:07+00:00",
                            "inputs": [
                                {
                                    "path": "s3://b/datasets/provider=ibge/resource=ibge/version=2024-10-13/run=r1",
                                }
                            ],
                        },
                    },
                ]
            }
        }
        LicenseArtifact().generate(metadata, "s3://bucket/out")
        by_label = {
            e["provider_label"]: e["accessed"]
            for e in json.loads(s3_store[("bucket", "out/license.json")])
        }
        assert by_label == {
            "open_addresses": "2026-11-02",
            "ibge": "2024-10-13",
        }

    def test_extracts_accessed_date_fallbacks(self, s3_store):
        metadata = {
            "dag": {
                "inputs": [
                    {
                        "provider": {"label": "p1", "name": "P1"},
                        "resource": {"label": "r1", "name": "R1"},
                        "collect_dag": {"started_at": "2026-10-05T08:00:00Z"},
                    },
                    {
                        "provider": {"label": "p2", "name": "P2"},
                        "resource": {
                            "label": "r2",
                            "name": "R2",
                            "version": "20260930",
                        },
                    },
                    {
                        "path": "s3://b/datasets/provider=p3/resource=r3/version=2026-08-15/run=r1",
                        "provider": {"label": "p3", "name": "P3"},
                        "resource": {"label": "r3", "name": "R3"},
                    },
                    {
                        "path": "s3://b/datasets/provider=p4/resource=r4/version=12345/run=r1",
                        "provider": {"label": "p4", "name": "P4"},
                        "resource": {"label": "r4", "name": "R4", "version": "12345"},
                    },
                    {
                        "provider": {"label": "p5", "name": "P5"},
                        "resource": {
                            "label": "r5",
                            "name": "R5",
                            "version": "2026-02-30",
                        },
                    },
                    {
                        "provider": {"label": "p6", "name": "P6"},
                        "resource": {
                            "label": "r6",
                            "name": "R6",
                            "version": "12340506",
                        },
                    },
                ]
            }
        }
        LicenseArtifact().generate(metadata, "s3://bucket/out")
        by_label = {
            e["provider_label"]: e["accessed"]
            for e in json.loads(s3_store[("bucket", "out/license.json")])
        }
        assert by_label == {
            "p1": "2026-10-05",
            "p2": "2026-09-30",
            "p3": "2026-08-15",
            "p4": "",
            "p5": "",
            "p6": "",
        }

    def test_sibling_dag_without_inputs_does_not_override_nested_collect_date(
        self, s3_store
    ):
        metadata = {
            "theme_promote_dag": {
                "inputs": [
                    {
                        "provider": {"label": "p", "name": "P"},
                        "resource": {"label": "r", "name": "R"},
                        "dataset_addresses_ingest_dag": {
                            "completed_at": "2026-12-08T17:35:07+00:00",
                            "inputs": [
                                {
                                    "dataset_addresses_collect_dag": {
                                        "completed_at": "2026-11-02T10:05:25+00:00",
                                    }
                                }
                            ],
                        },
                        "dataset_qa_dag": {
                            "completed_at": "2026-12-09T01:00:00+00:00",
                        },
                    }
                ]
            }
        }
        LicenseArtifact().generate(metadata, "s3://bucket/out")
        entries = json.loads(s3_store[("bucket", "out/license.json")])
        assert entries[0]["accessed"] == "2026-11-02"

    def test_merges_accessed_keeping_latest_date(self, s3_store):
        provider = {"label": "p", "name": "P"}
        resource = {"label": "r", "name": "R"}
        metadata = {
            "rc_dag": {
                "inputs": [
                    {
                        "path": "s3://b/theme_promote/theme=addresses/run=r1",
                        "inner": {
                            "inputs": [
                                {
                                    "provider": provider,
                                    "resource": {**resource, "version": "20260101"},
                                }
                            ]
                        },
                    },
                    {
                        "path": "s3://b/theme_promote/theme=buildings/run=r1",
                        "inner": {
                            "inputs": [
                                {
                                    "provider": provider,
                                    "resource": {**resource, "version": "20260515"},
                                }
                            ]
                        },
                    },
                ]
            }
        }
        LicenseArtifact().generate(metadata, "s3://bucket/out")
        entries = json.loads(s3_store[("bucket", "out/license.json")])
        assert len(entries) == 1
        assert entries[0]["accessed"] == "2026-05-15"


class TestRenderAttributionMdx:
    def test_groups_entries_by_theme(self):
        entries = [
            {
                "provider_name": "Esri",
                "resource_name": "Esri Community Maps",
                "provider_url": "https://esri.com",
                "license_type": "CC-BY-4.0",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "requires_attribution": True,
                "attribution": "Esri contributors",
                "themes": ["buildings"],
            },
            {
                "provider_name": "OSM",
                "resource_name": "OpenStreetMap",
                "provider_url": "https://openstreetmap.org",
                "license_type": "ODbL",
                "license_url": "https://opendatacommons.org/licenses/odbl/",
                "requires_attribution": True,
                "attribution": "© OpenStreetMap contributors",
                "themes": ["buildings", "transportation"],
            },
        ]
        body = render_attribution_mdx(entries)

        assert "### Buildings" in body
        assert "### Transportation" in body
        # OSM appears in both sections
        assert body.count("OpenStreetMap") == 2
        # Esri only in buildings
        assert body.count("Esri contributors") == 1

    def test_section_structure(self):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "R",
                "provider_url": "https://p.example",
                "license_type": "MIT",
                "license_url": "https://mit.example",
                "requires_attribution": False,
                "attribution": "",
                "themes": ["places"],
            }
        ]
        body = render_attribution_mdx(entries)
        expected = (
            "<details>\n"
            "    <summary>\n"
            "### Places\n"
            "    </summary>\n"
            "- [R](https://p.example). Available under [MIT](https://mit.example).\n"
            "</details>\n"
        )
        assert body == expected

    def test_uses_attribution_text_when_required(self):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "Some Resource",
                "provider_url": "https://p.example",
                "license_type": "ODbL",
                "license_url": "https://odbl.example",
                "requires_attribution": True,
                "attribution": "© P contributors",
                "themes": ["base"],
            }
        ]
        body = render_attribution_mdx(entries)
        assert "[© P contributors](https://p.example)" in body
        assert "Some Resource" not in body

    def test_dedupes_identical_attribution_lines(self):
        def entry(resource, license_type="ODbL"):
            return {
                "provider_name": "OSM",
                "resource_name": resource,
                "provider_url": "https://openstreetmap.org",
                "license_type": license_type,
                "license_url": f"https://{license_type}.example",
                "requires_attribution": True,
                "attribution": "© OpenStreetMap contributors",
                "themes": ["base"],
            }

        body = render_attribution_mdx(
            [entry("coastlines"), entry("planet"), entry("other", "CC0")]
        )
        assert body.count("[ODbL](https://ODbL.example)") == 1
        assert body.count("[CC0](https://CC0.example)") == 1

    def test_falls_back_to_resource_name(self):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "Plain Resource",
                "provider_url": "https://p.example",
                "license_type": "CC0",
                "license_url": "https://cc0.example",
                "requires_attribution": False,
                "attribution": "",
                "themes": ["places"],
            }
        ]
        body = render_attribution_mdx(entries)
        assert "[Plain Resource](https://p.example)" in body

    def test_skips_entries_without_themes(self):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "R",
                "provider_url": "",
                "license_type": "",
                "license_url": "",
                "requires_attribution": False,
                "attribution": "",
                "themes": [],
            }
        ]
        assert render_attribution_mdx(entries) == ""

    def test_handles_missing_url_or_license(self):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "R",
                "provider_url": "",
                "license_type": "",
                "license_url": "",
                "requires_attribution": False,
                "attribution": "",
                "themes": ["places"],
            }
        ]
        body = render_attribution_mdx(entries)
        assert "- R." in body

    def test_themes_with_underscores_are_titled(self):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "R",
                "provider_url": "https://p.example",
                "license_type": "MIT",
                "license_url": "https://mit.example",
                "requires_attribution": False,
                "attribution": "",
                "themes": ["release_candidate"],
            }
        ]
        assert "### Release Candidate" in render_attribution_mdx(entries)

    @pytest.mark.parametrize(
        "theme,expected_fragment",
        [
            (
                "addresses",
                "**License for theme:** The addresses data comes from a variety of sources.",
            ),
            (
                "base",
                "**License for theme:** [ODbL](https://opendatacommons.org/licenses/odbl/)",
            ),
            (
                "buildings",
                "**License for theme:** [ODbL](https://opendatacommons.org/licenses/odbl/)",
            ),
            (
                "divisions",
                "**License for theme:** [ODbL](https://opendatacommons.org/licenses/odbl/)",
            ),
            (
                "transportation",
                "**License for theme:** [ODbL](https://opendatacommons.org/licenses/odbl/)",
            ),
        ],
    )
    def test_theme_license_statements(self, theme, expected_fragment):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "R",
                "provider_url": "https://p.example",
                "license_type": "CC-BY-4.0",
                "license_url": "https://cc.example",
                "requires_attribution": False,
                "attribution": "",
                "themes": [theme],
            }
        ]
        body = render_attribution_mdx(entries)
        assert f"    </summary>\n{expected_fragment}" in body

    def test_places_omits_theme_license_statement(self):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "R",
                "provider_url": "https://p.example",
                "license_type": "CDLA-Permissive-2.0",
                "license_url": "",
                "requires_attribution": False,
                "attribution": "",
                "themes": ["places"],
            }
        ]
        assert "**License for theme:**" not in render_attribution_mdx(entries)

    def test_accessed_date_only_rendered_for_addresses(self):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "R",
                "provider_url": "https://p.example",
                "data_location": "https://data.example",
                "license_type": "CC-BY-4.0",
                "license_url": "https://cc.example",
                "requires_attribution": False,
                "attribution": "",
                "accessed": "2026-11-17",
                "themes": ["addresses", "buildings"],
            }
        ]
        body = render_attribution_mdx(entries)
        addr_section, bldg_section = body.split("\n\n")
        assert "### Addresses" in addr_section
        assert "Accessed: 2026-11-17." in addr_section
        assert "### Buildings" in bldg_section
        assert "Accessed:" not in bldg_section


class TestAttributionArtifact:
    @pytest.fixture()
    def s3_store(self, monkeypatch):
        store: dict[tuple[str, str], bytes] = {}
        mock_client = MagicMock()

        def _put_object(Bucket, Key, Body, **_kwargs):
            store[(Bucket, Key)] = Body if isinstance(Body, bytes) else Body.encode()

        def _get_object(Bucket, Key):
            if (Bucket, Key) not in store:
                error_response = {
                    "Error": {"Code": "NoSuchKey", "Message": "Not found"}
                }
                raise ClientError(error_response, "GetObject")
            body = MagicMock()
            body.read.return_value = store[(Bucket, Key)]
            return {"Body": body}

        mock_client.put_object = MagicMock(side_effect=_put_object)
        mock_client.get_object = MagicMock(side_effect=_get_object)
        monkeypatch.setattr(
            "overture_core.cloud.aws.object.boto3",
            MagicMock(client=MagicMock(return_value=mock_client)),
        )
        return store

    def test_reads_license_json_and_writes_mdx(self, s3_store):
        entries = [
            {
                "provider_name": "P",
                "resource_name": "R",
                "provider_url": "https://p.example",
                "license_type": "MIT",
                "license_url": "https://mit.example",
                "requires_attribution": False,
                "attribution": "",
                "themes": ["places"],
            }
        ]
        s3_store[("bucket", "out/license.json")] = json.dumps(entries).encode()

        AttributionArtifact().generate({}, "s3://bucket/out")

        assert ("bucket", "out/attribution.mdx") in s3_store
        body = s3_store[("bucket", "out/attribution.mdx")].decode()
        assert "### Places" in body
        assert "[R](https://p.example)" in body

    def test_skips_when_license_json_missing(self, s3_store):
        AttributionArtifact().generate({}, "s3://bucket/out")
        assert ("bucket", "out/attribution.mdx") not in s3_store

    def test_skips_when_no_entry_has_a_theme(self, s3_store):
        s3_store[("bucket", "out/license.json")] = json.dumps(
            [{"resource_name": "R", "themes": []}]
        ).encode()

        AttributionArtifact().generate({}, "s3://bucket/out")

        assert ("bucket", "out/attribution.mdx") not in s3_store


# Expected outputs for SAMPLE_METADATA with a ``theme=buildings`` path on
# ``theme_assemble_dag`` (originally ported from overture-core 1.15.3 /
# OvertureMaps/overture-core#168 and updated as the artifact format evolves).
EXPECTED_LICENSE = [
    {
        "provider_name": "Esri",
        "provider_label": "esri",
        "provider_url": "https://esri.com",
        "data_location": "",
        "resource_name": "Esri Community Maps",
        "resource_label": "community_maps_buildings",
        "license_type": "CC-BY-4.0",
        "license_name": "",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "license_notice": "",
        "requires_attribution": True,
        "attribution": "Esri Community Maps contributors",
        "coverage_description": "Global",
        "coverage_areas": ["GLOBAL"],
        "accessed": "2026-01-01",
        "themes": ["buildings"],
    },
    {
        "provider_name": "OpenStreetMap",
        "provider_label": "osm",
        "provider_url": "https://openstreetmap.org",
        "data_location": "",
        "resource_name": "OSM Buildings",
        "resource_label": "buildings",
        "license_type": "ODbL-1.0",
        "license_name": "",
        "license_url": "https://opendatacommons.org/licenses/odbl/",
        "license_notice": "",
        "requires_attribution": True,
        "attribution": "OpenStreetMap contributors",
        "coverage_description": "Global",
        "coverage_areas": ["GLOBAL"],
        "accessed": "2026-01-01",
        "themes": ["buildings"],
    },
]

EXPECTED_ATTRIBUTION = (
    "<details>\n"
    "    <summary>\n"
    "### Buildings\n"
    "    </summary>\n"
    "**License for theme:** [ODbL](https://opendatacommons.org/licenses/odbl/)\n"
    "- [Esri Community Maps contributors](https://esri.com)."
    " Available under [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/).\n"
    "- [OpenStreetMap contributors](https://openstreetmap.org)."
    " Available under [ODbL-1.0](https://opendatacommons.org/licenses/odbl/).\n"
    "</details>\n"
)


class TestRecordedOutput:
    @pytest.fixture()
    def s3_store(self, monkeypatch):
        store: dict[tuple[str, str], bytes] = {}
        client = MagicMock()
        client.put_object = lambda Bucket, Key, Body, **_kw: store.__setitem__(
            (Bucket, Key), Body
        )

        def get_object(Bucket, Key):
            return {
                "Body": MagicMock(read=MagicMock(return_value=store[(Bucket, Key)]))
            }

        client.get_object = get_object
        monkeypatch.setattr(
            "overture_core.cloud.aws.object.boto3",
            MagicMock(client=MagicMock(return_value=client)),
        )
        return store

    def test_registered_artifacts_write_the_core_1_x_files(self, s3_store, monkeypatch):
        metadata = json.loads(json.dumps(SAMPLE_METADATA))
        metadata["theme_assemble_dag"]["path"] = (
            "s3://bucket/theme_stage/theme=buildings/run=r1"
        )
        monkeypatch.setattr(core_artifacts, "ARTIFACT_REGISTRY", {})
        register_artifacts()

        for artifact in core_artifacts.ARTIFACT_REGISTRY.values():
            artifact.generate(metadata, "s3://bucket/out")

        assert s3_store[("bucket", "out/license.json")] == json.dumps(
            EXPECTED_LICENSE, indent=2
        ).encode("utf-8")
        assert (
            s3_store[("bucket", "out/attribution.mdx")].decode("utf-8")
            == EXPECTED_ATTRIBUTION
        )


class TestRegisterArtifacts:
    @pytest.fixture()
    def registry(self, monkeypatch):
        registry: dict[str, MetadataArtifact] = {}
        monkeypatch.setattr(core_artifacts, "ARTIFACT_REGISTRY", registry)
        return registry

    def test_import_registers_nothing(self):
        # Importing the module above must not have touched the real registry.
        assert "license" not in core_artifacts.ARTIFACT_REGISTRY

    def test_registers_license_then_attribution(self, registry):
        register_artifacts()
        # Attribution reads license.json, so license must run first.
        assert list(registry) == ["license", "attribution"]
        assert isinstance(registry["license"], LicenseArtifact)
        assert isinstance(registry["attribution"], AttributionArtifact)

    def test_repeat_calls_are_no_ops(self, registry):
        register_artifacts()
        first = dict(registry)
        register_artifacts()
        assert registry == first
