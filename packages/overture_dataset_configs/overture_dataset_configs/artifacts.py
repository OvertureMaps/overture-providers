"""License and attribution bundle artifacts built from dataset configs.

``LicenseArtifact`` writes ``license.json`` from the ``provider`` and
``resource`` sections in a bundle's metadata. ``AttributionArtifact`` renders
``attribution.mdx`` from that ``license.json``. Both are `MetadataArtifact`
subclasses from ``overture_core.artifacts``.

Importing this module registers nothing. Call `register_artifacts` once before
running ``ARTIFACT_REGISTRY``; it is safe to call repeatedly.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from typing_extensions import override

from overture_core.artifacts import (
    MetadataArtifact,
    find_nodes_with_context,
    has_keys,
    register_artifact,
)
from overture_dataset_configs.attribution import (
    license_entry,
    render_attribution_bullet,
)

log = logging.getLogger(__name__)

_THEME_IN_PATH = re.compile(r"(?:^|/)theme=([^/]+)")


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
        return list(by_key.values())

    @staticmethod
    def _extract(node: dict[str, Any]) -> dict[str, Any]:
        return license_entry(node["provider"], node["resource"])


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
        # Distinct resources can render identical bullets; keep one of each.
        unique = dict.fromkeys(
            render_attribution_bullet(e)
            for e in sorted(by_theme[theme], key=lambda e: e["resource_name"])
        )
        bullets = "\n".join(unique)
        sections.append(
            "<details>\n"
            "    <summary>\n"
            f"### {title}\n"
            "    </summary>\n"
            f"{bullets}\n"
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
