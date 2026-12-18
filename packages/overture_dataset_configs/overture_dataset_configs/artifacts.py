"""License and attribution bundle artifacts built from dataset configs.

``LicenseArtifact`` writes ``license.json`` from the ``provider`` and
``resource`` sections in a bundle's metadata. ``AttributionArtifact`` renders
``attribution.mdx`` from that ``license.json``. Both are `MetadataArtifact`
subclasses from ``overture_core.artifacts``.

Importing this module registers nothing. Call `register_artifacts` once before
running ``ARTIFACT_REGISTRY``; it is safe to call repeatedly.
"""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

import pycountry
from typing_extensions import override

from overture_core.artifacts import (
    MetadataArtifact,
    find_nodes_with_context,
    has_keys,
    register_artifact,
)
from overture_dataset_configs.attribution import (
    _display_name,
    license_entry,
    render_attribution_bullet,
)

log = logging.getLogger(__name__)

_THEME_IN_PATH = re.compile(r"(?:^|/)theme=([^/]+)")
_VERSION_IN_PATH = re.compile(r"(?:^|/)version=([^/]+)")
_ISO_DATE_PREFIX = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:$|[T\s._-])")
_COMPACT_DATE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")

_ODBL_STATEMENT = (
    "**License for theme:** [ODbL](https://opendatacommons.org/licenses/odbl/)"
)

# Theme-level licenses for attribution.mdx
THEME_LICENSES: Mapping[str, str] = MappingProxyType(
    {
        "addresses": (
            "**License for theme:** The addresses data comes from a variety"
            " of sources. Some require attribution or have special terms."
            " These terms are outlined below."
        ),
        "base": _ODBL_STATEMENT,
        "buildings": _ODBL_STATEMENT,
        "divisions": _ODBL_STATEMENT,
        "transportation": _ODBL_STATEMENT,
    }
)


def _parse_date(value: Any) -> str:
    """Normalize a ``YYYY-MM-DD...`` or ``YYYYMMDD`` string to ``YYYY-MM-DD``."""
    if not isinstance(value, str) or not value:
        return ""
    match = _ISO_DATE_PREFIX.match(value) or _COMPACT_DATE.match(value)
    if not match:
        return ""
    year, month, day = (int(part) for part in match.groups())
    if not (1970 <= year <= 2100):
        return ""
    try:
        return datetime.date(year, month, day).isoformat()
    except ValueError:
        return ""


def _version_date(node: Mapping[str, Any]) -> str:
    """Extract a ``YYYY-MM-DD`` date from *node*'s ``resource.version`` or ``path``."""
    resource = node.get("resource")
    if isinstance(resource, Mapping):
        date = _parse_date(resource.get("version"))
        if date:
            return date

    path = node.get("path")
    if isinstance(path, str):
        match = _VERSION_IN_PATH.search(path)
        if match:
            return _parse_date(match.group(1))
    return ""


def _leaf_dag_dates(node: Mapping[str, Any]) -> list[str]:
    """Return ``YYYY-MM-DD`` dates from the deepest DAG sections under *node*.

    When *node* is an ingest bundle whose ``inputs`` contain a collect bundle,
    descending into ``inputs`` yields the collection date rather than the later
    ingest date (or a later sibling DAG sharing the same bundle directory).
    """
    nested_dates: list[str] = []
    self_dates: list[str] = []
    for key, value in node.items():
        if key in {"provider", "resource"} or not isinstance(value, Mapping):
            continue
        child_dates: list[str] = []
        inputs = value.get("inputs")
        if isinstance(inputs, list):
            for item in inputs:
                if not isinstance(item, Mapping):
                    continue
                item_dates = _leaf_dag_dates(item)
                if item_dates:
                    child_dates.extend(item_dates)
                else:
                    ver_date = _version_date(item)
                    if ver_date:
                        child_dates.append(ver_date)
        if child_dates:
            nested_dates.extend(child_dates)
        else:
            date = _parse_date(value.get("completed_at")) or _parse_date(
                value.get("started_at")
            )
            if date:
                self_dates.append(date)
    return nested_dates or self_dates


def _extract_accessed_date(node: dict[str, Any]) -> str:
    """Extract a ``YYYY-MM-DD`` collection date from a matched metadata node.

    Descends into nested DAG ``inputs`` to prefer the leaf collection DAG's
    ``completed_at`` / ``started_at`` over an outer ingest DAG's timestamp,
    falling back to a date-shaped ``version`` on ``resource`` or ``path``.
    """
    dag_dates = _leaf_dag_dates(node)
    if dag_dates:
        return max(dag_dates)
    return _version_date(node)


def _accumulate_themes(node: dict[str, Any], themes: frozenset[str]) -> frozenset[str]:
    """Augment *themes* with any ``theme=X`` segments in node's ``path``."""
    path = node.get("path")
    if isinstance(path, str):
        return themes | frozenset[str](_THEME_IN_PATH.findall(path))
    return themes


class LicenseArtifact(MetadataArtifact):
    """
    Extract license/attribution info from all input entries.
    The way these fields are represented + extracted is coupled to the structure
    of the dataset config files (see ``overture_dataset_configs.schema``)
    """

    name = "license"

    _PATTERN = {
        "provider": has_keys("label", "name"),
        "resource": has_keys("label", "name"),
    }

    @override
    def generate(self, metadata: dict[str, Any], bundle_uri: str) -> None:
        entries = self.entries(metadata)
        if not entries:
            log.info("No license data found in metadata for %s", bundle_uri)
            return

        self._write_json(bundle_uri, "license.json", entries)
        log.info(
            "Wrote %d license entries to %s/license.json", len(entries), bundle_uri
        )

    @classmethod
    def entries(cls, metadata: dict[str, Any]) -> list[dict[str, Any]]:
        """License entries for every provider/resource node in *metadata*.

        Entries with the same provider+resource are merged so a license that
        applies to multiple themes lists them all. Keyed on labels (the
        stable Dataset.dataset_id components), not display names.
        """
        by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for node, themes in find_nodes_with_context(
            metadata, cls._PATTERN, _accumulate_themes, frozenset()
        ):
            entry = cls._extract(node)
            key = (entry["provider_label"], entry["resource_label"])
            existing = by_key.get(key)
            if existing is None:
                entry["themes"] = sorted(themes)
                by_key[key] = entry
            else:
                existing["themes"] = sorted(set(existing["themes"]) | themes)
                if entry.get("accessed", "") > existing.get("accessed", ""):
                    existing["accessed"] = entry["accessed"]
        return list(by_key.values())

    @staticmethod
    def _extract(node: dict[str, Any]) -> dict[str, Any]:
        entry = license_entry(node["provider"], node["resource"])
        entry["accessed"] = _extract_accessed_date(node)
        return entry


# ISO 3166-2 entries whose pycountry names are inverted or non-English
_SUBDIVISION_NAME_OVERRIDES: Mapping[str, str] = MappingProxyType(
    {
        "BE-BRU": "Brussels",
        "BE-VLG": "Flanders",
        "BE-WAL": "Wallonia",
    }
)


def _country_name(code: str) -> str:
    """Resolve an ISO 3166-1 alpha-2 code to its display name, falling back to *code*."""
    country = pycountry.countries.get(alpha_2=code)
    if country is None:
        return code
    return str(getattr(country, "common_name", None) or country.name)


def _subdivision_name(code: str) -> str:
    """Resolve an ISO 3166-2 code to its display name, falling back to *code*."""
    if code in _SUBDIVISION_NAME_OVERRIDES:
        return _SUBDIVISION_NAME_OVERRIDES[code]
    subdivision = pycountry.subdivisions.get(code=code)
    if subdivision is None:
        return code
    return str(subdivision.name)


def _unique_bullets(
    entries: list[dict[str, Any]], *, include_accessed: bool = False
) -> list[str]:
    ordered = sorted(
        entries,
        key=lambda e: (
            _display_name(e).lower(),
            (e.get("resource_name") or "").lower(),
        ),
    )
    if not include_accessed:
        return list(dict.fromkeys(render_attribution_bullet(e) for e in ordered))

    by_base: dict[str, tuple[dict[str, Any], str]] = {}
    for entry in ordered:
        base = render_attribution_bullet(entry)
        accessed = entry.get("accessed") or ""
        if base not in by_base or accessed > by_base[base][1]:
            by_base[base] = (entry, accessed)
    return [
        render_attribution_bullet(entry, include_accessed=True)
        for entry, _ in by_base.values()
    ]


def _render_us_section(entries: list[dict[str, Any]]) -> str:
    """Render ``#### United States`` with national bullets and ``##### State`` subsections."""
    national: list[dict[str, Any]] = []
    by_state: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        states = list(
            dict.fromkeys(
                s
                for s in (entry.get("coverage_subdivisions") or [])
                if isinstance(s, str) and s.startswith("US-")
            )
        )
        if not states:
            national.append(entry)
        else:
            for state in states:
                by_state.setdefault(state, []).append(entry)

    blocks: list[str] = []
    header_lines = [f"#### {_country_name('US')}"]
    if national:
        header_lines.extend(_unique_bullets(national, include_accessed=True))
    blocks.append("\n".join(header_lines))

    for state in sorted(by_state, key=lambda s: _subdivision_name(s).lower()):
        bullets = _unique_bullets(by_state[state], include_accessed=True)
        blocks.append("\n".join([f"##### {_subdivision_name(state)}", *bullets]))

    return "\n\n".join(blocks)


def _render_country_section(code: str, entries: list[dict[str, Any]]) -> str:
    """Render a non-US ``#### <Country>`` block.

    When a country has multiple distinct sources, entries tied to a single
    ISO 3166-2 subdivision whose base bullet (ignoring ``Accessed:``) is unique
    within the country are prefixed with ``<Subdivision> data from ``. Shared
    national sources split across regional files (e.g. France, Japan, Brazil)
    stay unprefixed so they collapse cleanly.
    """
    base_by_idx = [render_attribution_bullet(e) for e in entries]
    base_counts: dict[str, int] = {}
    for base in base_by_idx:
        base_counts[base] = base_counts.get(base, 0) + 1

    if len(base_counts) <= 1:
        bullets = _unique_bullets(entries, include_accessed=True)
        return "\n".join([f"#### {_country_name(code)}", *bullets])

    prefix_prefix = f"{code}-"
    by_key: dict[str, tuple[tuple[bool, str, str, str], dict[str, Any], str, str]] = {}
    for entry, base in zip(entries, base_by_idx, strict=True):
        subs = list(
            dict.fromkeys(
                s
                for s in (entry.get("coverage_subdivisions") or [])
                if isinstance(s, str) and s.startswith(prefix_prefix)
            )
        )
        sub_name = (
            _subdivision_name(subs[0])
            if len(subs) == 1 and base_counts[base] == 1
            else ""
        )
        if sub_name and _display_name(entry).lower().startswith(sub_name.lower()):
            sub_name = ""
        prefix = f"{sub_name} data from " if sub_name else ""
        base_key = f"{prefix}{base}"
        accessed = entry.get("accessed") or ""
        sort_key = (
            bool(sub_name),
            sub_name.lower(),
            _display_name(entry).lower(),
            (entry.get("resource_name") or "").lower(),
        )
        existing = by_key.get(base_key)
        if existing is None:
            by_key[base_key] = (sort_key, entry, prefix, accessed)
        else:
            best_sort = min(existing[0], sort_key)
            if accessed > existing[3]:
                by_key[base_key] = (best_sort, entry, prefix, accessed)
            else:
                by_key[base_key] = (best_sort, existing[1], existing[2], existing[3])

    bullets = [
        render_attribution_bullet(entry, include_accessed=True, prefix=prefix)
        for _, entry, prefix, _ in sorted(by_key.values(), key=lambda item: item[0])
    ]
    return "\n".join([f"#### {_country_name(code)}", *bullets])


def _render_addresses_body(entries: list[dict[str, Any]]) -> str:
    """Render the Addresses section grouped by ``#### Country`` and US ``##### State``."""
    unscoped: list[dict[str, Any]] = []
    by_country: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        countries = [
            c
            for c in dict.fromkeys(entry.get("coverage_areas") or [])
            if isinstance(c, str) and c and c != "GLOBAL"
        ]
        if not countries:
            unscoped.append(entry)
        else:
            for code in countries:
                by_country.setdefault(code, []).append(entry)

    blocks: list[str] = []
    if unscoped:
        blocks.append("\n".join(_unique_bullets(unscoped, include_accessed=True)))
    for code in sorted(by_country, key=lambda c: _country_name(c).lower()):
        if code == "US":
            blocks.append(_render_us_section(by_country[code]))
        else:
            blocks.append(_render_country_section(code, by_country[code]))
    return "\n\n".join(blocks)


def render_attribution_mdx(entries: list[dict[str, Any]]) -> str:
    """Render license entries as the body of an attribution.mdx file.

    Produces one ``<details>`` block per theme, with a bullet list of
    sources inside. Entries with multiple themes appear under each.
    Entries with no themes are skipped. Identical lines within a theme are
    collapsed; entries with the same attribution but a different license
    render differently and stay distinct.
    """
    by_theme: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        for theme in entry.get("themes") or []:
            by_theme.setdefault(theme, []).append(entry)

    sections: list[str] = []
    for theme in sorted(by_theme):
        title = theme.replace("_", " ").title()
        theme_license = THEME_LICENSES.get(theme)
        if theme == "addresses":
            content = _render_addresses_body(by_theme[theme])
            sep = "\n\n"
        else:
            content = "\n".join(_unique_bullets(by_theme[theme]))
            sep = "\n"
        body_content = (
            f"{theme_license}{sep}{content}" if theme_license is not None else content
        )
        sections.append(
            "<details>\n"
            "    <summary>\n"
            f"### {title}\n"
            "    </summary>\n"
            f"{body_content}\n"
            "</details>"
        )
    return "\n\n".join(sections) + "\n" if sections else ""


class AttributionArtifact(MetadataArtifact):
    """Render an attribution.mdx body from the bundle's license.json."""

    name = "attribution"

    @override
    def generate(self, metadata: dict[str, Any], bundle_uri: str) -> None:
        try:
            entries = self._read_json(bundle_uri, "license.json")
        except Exception as exc:
            log.info(
                "Skipping attribution.mdx for %s: cannot read license.json (%s)",
                bundle_uri,
                exc,
            )
            return

        body = render_attribution_mdx(entries or [])
        if not body:
            log.info("No themed entries; skipping attribution.mdx for %s", bundle_uri)
            return

        self._write_text(
            bundle_uri, "attribution.mdx", body, content_type="text/markdown"
        )
        log.info("Wrote attribution.mdx to %s", bundle_uri)


# Shared instances: register_artifact rejects a second instance under one name.
_LICENSE = LicenseArtifact()
_ATTRIBUTION = AttributionArtifact()


def register_artifacts() -> None:
    """Add the license and attribution artifacts to core's ``ARTIFACT_REGISTRY``.

    Attribution reads the ``license.json`` that license writes, so license
    registers first and runs first. Repeated calls are no-ops.
    """
    register_artifact(_LICENSE)
    register_artifact(_ATTRIBUTION)
