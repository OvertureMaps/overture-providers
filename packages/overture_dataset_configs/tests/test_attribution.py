"""Tests for license entries and their txt/md rendering."""

import pytest

from overture_dataset_configs.attribution import (
    entries_from_file,
    license_entry,
    render_attribution_bullet,
    render_markdown,
    render_text,
)
from overture_dataset_configs.schema import validate_file


@pytest.fixture()
def acme_entries(datasets_dir):
    return entries_from_file(validate_file(datasets_dir / "acme.json"))


class TestLicenseEntry:
    def test_flattens_full_resource(self, datasets_dir):
        entry = entries_from_file(
            validate_file(datasets_dir / "acme.json"), {"planet"}
        )[0]
        assert entry == {
            "provider_name": "Acme Maps",
            "provider_label": "acme",
            "provider_url": "https://acme.example/",
            "data_location": "",
            "resource_name": "Acme Maps",
            "resource_label": "planet",
            "license_type": "ODbL-1.0",
            "license_name": "",
            "license_url": "https://acme.example/license",
            "license_notice": "",
            "requires_attribution": True,
            "attribution": "© Acme Maps contributors",
            "coverage_description": "Global",
            "coverage_areas": ["GLOBAL"],
            "coverage_subdivisions": [],
            "notice": "",
        }

    def test_tolerates_missing_sections(self):
        entry = license_entry(
            {"label": "p", "name": "P"},
            {"label": "r", "name": "R"},
        )
        assert entry["license_type"] == ""
        assert entry["provider_url"] == ""
        assert entry["requires_attribution"] is False
        assert entry["coverage_areas"] == []

    def test_missing_license_is_empty(self, datasets_dir):
        (entry,) = entries_from_file(validate_file(datasets_dir / "nolic.json"))
        assert entry["license_type"] == ""
        assert entry["license_url"] == ""

    def test_null_license_type_is_preserved(self):
        entry = license_entry(
            {"label": "p", "name": "P"},
            {"label": "r", "name": "R", "collection": {"license": {"type": None}}},
        )
        assert entry["license_type"] is None

    def test_extracts_data_location_name_notice_and_archive_fallbacks(self):
        entry = license_entry(
            {
                "label": "p",
                "name": "P",
                "url": {"primary": "", "archive": "https://web.archive.org/p"},
            },
            {
                "label": "r",
                "name": "R",
                "collection": {
                    "data_location": {
                        "primary": "",
                        "archive": "https://web.archive.org/data",
                    },
                    "license": {
                        "url": {
                            "primary": "",
                            "archive": "https://web.archive.org/lic",
                        },
                        "type": "LicenseRef-Proprietary",
                        "name": "Open Government Licence – Vancouver",
                        "notice": "Copyright Example. [NOTICE.txt](https://example.com/n).",
                        "requires_attribution": True,
                        "attribution": "City of Vancouver",
                    },
                },
            },
        )
        assert entry["provider_url"] == "https://web.archive.org/p"
        assert entry["data_location"] == "https://web.archive.org/data"
        assert entry["license_url"] == "https://web.archive.org/lic"
        assert entry["license_name"] == "Open Government Licence – Vancouver"
        assert (
            entry["license_notice"]
            == "Copyright Example. [NOTICE.txt](https://example.com/n)."
        )

    def test_extracts_coverage_subdivisions(self):
        entry = license_entry(
            {"label": "p", "name": "P"},
            {
                "label": "r",
                "name": "R",
                "collection": {
                    "coverage": {
                        "areas": [
                            {"iso_3166_1": "US", "iso_3166_2": "US-CA"},
                            {"iso_3166_1": "US"},
                            {"iso_3166_1": "US", "iso_3166_2": "US-NY"},
                        ]
                    }
                },
            },
        )
        assert entry["coverage_areas"] == ["US", "US", "US"]
        assert entry["coverage_subdivisions"] == ["US-CA", "US-NY"]


class TestEntriesFromFile:
    def test_all_resources_by_default(self, acme_entries):
        assert [e["resource_label"] for e in acme_entries] == ["planet", "coastlines"]

    def test_subset_sorted_by_label(self, datasets_dir):
        ds = validate_file(datasets_dir / "acme.json")
        labels = [
            e["resource_label"] for e in entries_from_file(ds, {"planet", "coastlines"})
        ]
        assert labels == ["coastlines", "planet"]

    def test_unknown_resource_raises(self, datasets_dir):
        ds = validate_file(datasets_dir / "acme.json")
        with pytest.raises(KeyError, match="nope"):
            entries_from_file(ds, {"nope"})


class TestRenderBullet:
    def test_attribution_with_urls(self, acme_entries):
        assert render_attribution_bullet(acme_entries[0]) == (
            "- [© Acme Maps contributors](https://acme.example/). "
            "Available under [ODbL-1.0](https://acme.example/license)."
        )

    def test_falls_back_to_resource_name_without_attribution(self, datasets_dir):
        (entry,) = entries_from_file(validate_file(datasets_dir / "globex.json"))
        assert render_attribution_bullet(entry) == (
            "- [Globex Places](https://globex.example/). Available under CDLA-Permissive-2.0."
        )

    def test_no_urls_no_license(self, datasets_dir):
        (entry,) = entries_from_file(validate_file(datasets_dir / "nolic.json"))
        assert render_attribution_bullet(entry) == "- Stuff."

    def test_prefers_data_location_and_license_name_and_notice(self):
        entry = {
            "provider_url": "https://openaddresses.io/",
            "data_location": "https://data.example.org/addresses",
            "resource_name": "Example Addresses",
            "requires_attribution": True,
            "attribution": "Example Agency",
            "license_type": "LicenseRef-Proprietary",
            "license_name": "Open Government Licence",
            "license_url": "https://data.example.org/license",
            "license_notice": "Copyright 2026 Example. [NOTICE.txt](https://data.example.org/notice).",
            "accessed": "2026-11-17",
        }
        assert render_attribution_bullet(entry) == (
            "- [Example Agency](https://data.example.org/addresses)."
            " Available under [Open Government Licence](https://data.example.org/license)."
            " Copyright 2026 Example. [NOTICE.txt](https://data.example.org/notice)."
        )
        assert render_attribution_bullet(entry, include_accessed=True) == (
            "- [Example Agency](https://data.example.org/addresses)."
            " Available under [Open Government Licence](https://data.example.org/license)."
            " Copyright 2026 Example. [NOTICE.txt](https://data.example.org/notice)."
            " Accessed: 2026-11-17."
        )

    def test_include_accessed_omitted_when_empty(self):
        entry = {
            "provider_url": "https://p.example/",
            "resource_name": "R",
            "license_type": "CC0-1.0",
            "accessed": "",
        }
        assert (
            render_attribution_bullet(entry, include_accessed=True)
            == "- [R](https://p.example/). Available under CC0-1.0."
        )

    @pytest.mark.parametrize(
        "provider_label,expected_distributor",
        [
            ("open_addresses", "OpenAddresses"),
            ("ibge", "AddressForAll"),
        ],
    )
    def test_renders_distributor_before_accessed(
        self, provider_label, expected_distributor
    ):
        entry = {
            "provider_label": provider_label,
            "data_location": "https://data.example/",
            "resource_name": "R",
            "license_type": "CC0-1.0",
            "accessed": "2026-11-17",
        }
        assert render_attribution_bullet(entry, include_accessed=True) == (
            "- [R](https://data.example/). Available under CC0-1.0."
            f" Distributed by {expected_distributor}. Accessed: 2026-11-17."
        )

    def test_omits_license_clause_for_unnamed_unlinked_license_ref(self):
        entry = {
            "provider_url": "https://www.tomtom.com/",
            "resource_name": "TomTom Orbis",
            "license_type": "LicenseRef-Proprietary",
            "license_name": "",
            "license_url": "",
        }
        assert (
            render_attribution_bullet(entry)
            == "- [TomTom Orbis](https://www.tomtom.com/)."
        )

    def test_keeps_license_clause_for_license_ref_with_name_or_url(self):
        with_name = {
            "provider_url": "https://example.com/",
            "resource_name": "R",
            "license_type": "LicenseRef-Proprietary",
            "license_name": "Custom License",
            "license_url": "",
        }
        assert (
            render_attribution_bullet(with_name)
            == "- [R](https://example.com/). Available under Custom License."
        )

        with_url = {
            "provider_url": "https://example.com/",
            "resource_name": "R",
            "license_type": "LicenseRef-Proprietary",
            "license_name": "",
            "license_url": "https://example.com/license",
        }
        assert render_attribution_bullet(with_url) == (
            "- [R](https://example.com/)."
            " Available under [LicenseRef-Proprietary](https://example.com/license)."
        )

    def test_uses_attribution_even_when_not_required(self):
        entry = {
            "data_location": "https://data.acgov.org/",
            "resource_name": "us/ca/alameda",
            "requires_attribution": False,
            "attribution": "Alameda County, CA",
            "license_type": "CC0-1.0",
        }
        assert (
            render_attribution_bullet(entry)
            == "- [Alameda County, CA](https://data.acgov.org/). Available under CC0-1.0."
        )

    def test_renders_prefix_before_name(self):
        entry = {
            "data_location": "https://data.example/",
            "resource_name": "Geomatics Yukon",
            "license_type": "CC-BY-4.0",
        }
        assert (
            render_attribution_bullet(entry, prefix="Yukon data from ")
            == "- Yukon data from [Geomatics Yukon](https://data.example/). Available under CC-BY-4.0."
        )

    def test_does_not_double_trailing_period(self):
        linked = {
            "data_location": "https://data.example/",
            "resource_name": "r",
            "attribution": "Instituto Nacional de Estatística, I.P.",
            "license_type": "CC-BY-4.0",
        }
        assert (
            render_attribution_bullet(linked)
            == "- [Instituto Nacional de Estatística, I.P.](https://data.example/) Available under CC-BY-4.0."
        )

        unlinked = {
            "resource_name": "r",
            "attribution": "Adapted from Statistics Canada.",
            "license_type": "CC-BY-4.0",
        }
        assert (
            render_attribution_bullet(unlinked)
            == "- Adapted from Statistics Canada. Available under CC-BY-4.0."
        )


class TestRenderMarkdown:
    def test_empty(self):
        assert render_markdown([]) == ""

    def test_groups_by_provider_and_dedupes_identical_bullets(self, datasets_dir):
        entries = []
        for name in ("acme.json", "globex.json"):
            entries += entries_from_file(validate_file(datasets_dir / name))
        out = render_markdown(entries, title="Attribution")
        assert out == (
            "# Attribution\n"
            "\n"
            "## Acme Maps\n"
            "\n"
            "- [© Acme Maps contributors](https://acme.example/). "
            "Available under [ODbL-1.0](https://acme.example/license).\n"
            "\n"
            "## Globex\n"
            "\n"
            "- [Globex Places](https://globex.example/). Available under CDLA-Permissive-2.0.\n"
        )


class TestRenderText:
    def test_empty(self):
        assert render_text([]) == ""

    def test_one_block_per_resource(self, acme_entries):
        out = render_text(acme_entries, title="T")
        assert out.startswith("T\n=\n")
        assert out.count("© Acme Maps contributors\n") == 2
        assert "  Resource: Acme Coastlines\n" in out
        assert "  License:  ODbL-1.0 <https://acme.example/license>\n" in out
        assert "  Coverage: Global\n" in out

    def test_omits_empty_fields(self, datasets_dir):
        out = render_text(entries_from_file(validate_file(datasets_dir / "nolic.json")))
        assert "License:" not in out
        assert "Coverage:" in out
        assert "  Provider: No License Co\n" in out

    def test_prefers_license_name_over_license_type(self):
        entries = [
            {
                "provider_name": "City of Vancouver",
                "provider_label": "vancouver",
                "provider_url": "https://opendata.vancouver.ca/",
                "resource_name": "Vancouver Addresses",
                "resource_label": "vancouver",
                "license_type": "LicenseRef-Proprietary",
                "license_name": "Open Government Licence – Vancouver",
                "license_url": "https://opendata.vancouver.ca/license",
                "requires_attribution": False,
                "attribution": "",
            }
        ]
        out = render_text(entries)
        assert (
            "  License:  Open Government Licence – Vancouver <https://opendata.vancouver.ca/license>\n"
            in out
        )
        assert "LicenseRef-Proprietary" not in out


class TestNoticesAndLicenseTexts:
    @pytest.fixture()
    def entries(self, acme_entries):
        return [{**e, "notice": "Copyright Acme. Changes: none."} for e in acme_entries]

    def test_defaults_match_attribution_only(self, entries):
        assert render_markdown(entries) == render_markdown(
            entries, attribution=True, notices=False, license_texts=None
        )
        assert "Notices" not in render_markdown(entries)
        assert "Notices" not in render_text(entries)

    def test_markdown_sections(self, entries):
        out = render_markdown(
            entries, notices=True, license_texts={"ODbL-1.0": "ODbL body"}
        )
        assert "## Notices" in out
        assert out.count("Copyright Acme. Changes: none.") == 1  # deduped per provider
        assert "## License Texts\n\n### ODbL-1.0\n\n~~~~text\nODbL body\n~~~~\n" in out
        assert out.index("## Notices") < out.index("## License Texts")

    def test_text_sections(self, entries):
        out = render_text(
            entries, notices=True, license_texts={"ODbL-1.0": "ODbL body"}
        )
        assert "Notices\n-------" in out
        assert "Copyright Acme." in out
        assert "License Texts\n-------------\n\nODbL-1.0\n\nODbL body\n" in out

    def test_attribution_can_be_omitted(self, entries):
        out = render_markdown(entries, attribution=False, notices=True)
        assert out.startswith("# Data Attribution\n\n## Notices")
        assert "Available under" not in out
        assert "Available under" not in render_text(
            entries, attribution=False, notices=True
        )


class TestNoticeFormatting:
    @staticmethod
    def _entry(resource_name, notice="Plain notice."):
        return {
            "provider_name": "Acme",
            "provider_label": "acme",
            "resource_name": resource_name,
            "notice": notice,
        }

    def test_heading_not_repeated_when_names_match(self):
        entries = [self._entry("Acme")]
        assert "### Acme\n" in render_markdown(entries, attribution=False, notices=True)
        assert "Acme: Acme" not in render_text(entries, attribution=False, notices=True)

    def test_heading_keeps_both_names_when_different(self):
        entries = [self._entry("Places")]
        assert "### Acme: Places\n" in render_markdown(
            entries, attribution=False, notices=True
        )
        assert "\nAcme: Places\n" in render_text(
            entries, attribution=False, notices=True
        )

    def test_markdown_link_rendered_for_text_only(self):
        entries = [self._entry("Acme", "See [NOTICE.txt](https://x.example/n).")]
        txt = render_text(entries, attribution=False, notices=True)
        md = render_markdown(entries, attribution=False, notices=True)
        assert "See NOTICE.txt <https://x.example/n>." in txt
        assert "[NOTICE.txt]" not in txt
        assert "See [NOTICE.txt](https://x.example/n)." in md

    def test_link_with_balanced_parentheses_in_url(self):
        url = "https://en.wikipedia.org/wiki/Function_(mathematics)"
        entries = [self._entry("Acme", f"See [reference]({url}).")]
        txt = render_text(entries, attribution=False, notices=True)
        assert f"See reference <{url}>." in txt
