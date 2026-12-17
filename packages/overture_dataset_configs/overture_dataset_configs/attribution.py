"""License / attribution entries derived from dataset config files.

A *license entry* is the flat dict shape written to a release's
``license.json``. This module owns how such an entry is extracted from a
provider/resource pair and how a list of entries is rendered as plain text or
Markdown.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from overture_dataset_configs.schema import DatasetFile
from overture_dataset_configs.spdx import is_license_ref

# Address providers that need "Distributed by <provider>"
_DISTRIBUTORS: Mapping[str, str] = MappingProxyType(
    {
        "open_addresses": "OpenAddresses",
        "ibge": "AddressForAll",
    }
)


def _resolve_url(url: Any) -> str:
    """Return a URL pair's ``primary`` URL, falling back to ``archive``."""
    if not isinstance(url, Mapping):
        return ""
    for key in ("primary", "archive"):
        value = url.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def license_entry(provider: dict[str, Any], resource: dict[str, Any]) -> dict[str, Any]:
    """Flatten a provider dict plus one of its resource dicts into a license entry.

    Both arguments follow the dataset file shape (see ``schema.DatasetFile``);
    missing optional sections degrade to empty strings / lists rather than raising.
    A license ``type`` of ``None`` is kept as ``None``, as the pipeline artifact has always emitted it.

    ``license_notice`` holds optional inline notice text (``license.notice``)
    appended to each rendered bullet, distinct from ``notice`` added by
    ``entries_from_file`` from ``license.text`` for the ``## Notices`` section.
    """
    collection = resource.get("collection") or {}
    license_data = collection.get("license") or {}
    coverage = collection.get("coverage") or {}

    return {
        "provider_name": provider["name"],
        "provider_label": provider["label"],
        "provider_url": _resolve_url(provider.get("url")),
        "data_location": _resolve_url(collection.get("data_location")),
        "resource_name": resource["name"],
        "resource_label": resource["label"],
        "license_type": license_data.get("type", ""),
        "license_name": license_data.get("name") or "",
        "license_url": _resolve_url(license_data.get("url")),
        "license_notice": license_data.get("notice") or "",
        "requires_attribution": license_data.get("requires_attribution", False),
        "attribution": license_data.get("attribution", ""),
        "coverage_description": coverage.get("description", ""),
        "coverage_areas": [a.get("iso_3166_1", "") for a in coverage.get("areas", [])],
        "coverage_subdivisions": [
            a["iso_3166_2"]
            for a in coverage.get("areas", [])
            if isinstance(a.get("iso_3166_2"), str) and a["iso_3166_2"]
        ],
    }


def entries_from_file(
    dataset: DatasetFile, resources: set[str] | None = None
) -> list[dict[str, Any]]:
    """License entries for a validated dataset file.

    ``resources`` restricts output to the given resource labels; ``None``
    means every resource in the file. Unknown labels raise ``KeyError``.
    """
    provider = dataset.provider.model_dump()
    available = {r.label: r for r in dataset.resources}
    if resources is None:
        selected = list(dataset.resources)
    else:
        missing = sorted(resources - available.keys())
        if missing:
            raise KeyError(
                f"resource(s) {missing} not found in provider '{dataset.provider.label}'; "
                f"available: {sorted(available)}"
            )
        selected = [available[label] for label in sorted(resources)]
    entries = []
    for r in selected:
        resource = r.model_dump()
        entry = license_entry(provider, resource)
        license_data = (resource.get("collection") or {}).get("license") or {}
        entry["notice"] = license_data.get("text") or ""
        entries.append(entry)
    return entries


def _display_name(entry: dict[str, Any]) -> str:
    attribution = entry.get("attribution")
    if (
        entry.get("requires_attribution")
        and isinstance(attribution, str)
        and attribution
    ):
        return attribution
    name = entry.get("resource_name")
    return name if isinstance(name, str) else ""


def render_attribution_bullet(
    entry: dict[str, Any], *, include_accessed: bool = False, prefix: str = ""
) -> str:
    """One Markdown bullet: ``- [name](url). Available under [license](license_url).``"""
    name = _display_name(entry)
    url = entry.get("data_location") or entry.get("provider_url") or ""
    license_name = entry.get("license_name") or ""
    license_type = entry.get("license_type") or ""
    license_url = entry.get("license_url") or ""
    if not license_name and not license_url and is_license_ref(license_type):
        license_display = ""
    else:
        license_display = license_name or license_type
    license_notice = (entry.get("license_notice") or "").strip()
    accessed = entry.get("accessed") or ""

    name_part = f"[{name}]({url})" if url else name
    if license_display and license_url:
        license_part = f" Available under [{license_display}]({license_url})."
    elif license_display:
        license_part = f" Available under {license_display}."
    else:
        license_part = ""
    notice_part = f" {license_notice}" if license_notice else ""
    distributor = _DISTRIBUTORS.get(entry.get("provider_label") or "", "")
    distributor_part = f" Distributed by {distributor}." if distributor else ""
    accessed_part = f" Accessed: {accessed}." if include_accessed and accessed else ""
    return (
        f"- {prefix}{name_part}.{license_part}"
        f"{notice_part}{distributor_part}{accessed_part}"
    )


def _sorted(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        entries, key=lambda e: (e["provider_name"].lower(), e["resource_name"].lower())
    )


_MD_LINK = re.compile(r"\[([^\]]+)\]\(((?:[^()\s]|\([^()\s]*\))+)\)")


def _plain_links(text: str) -> str:
    """Rewrite Markdown ``[label](url)`` links as ``label <url>``."""
    return _MD_LINK.sub(r"\1 <\2>", text)


def _notices(entries: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """``(heading, notice text)`` per provider/notice pair, in sorted order, deduplicated."""
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for entry in _sorted(entries):
        notice = (entry.get("notice") or "").strip()
        key = (entry["provider_label"], notice)
        if not notice or key in seen:
            continue
        seen.add(key)
        provider, resource = entry["provider_name"], entry["resource_name"]
        heading = provider if provider == resource else f"{provider}: {resource}"
        out.append((heading, notice))
    return out


def render_markdown(
    entries: list[dict[str, Any]],
    title: str = "Data Attribution",
    *,
    attribution: bool = True,
    notices: bool = False,
    license_texts: Mapping[str, str] | None = None,
) -> str:
    """Render entries as a Markdown document grouped by provider.

    Resources from one provider that render to an identical attribution line
    collapse to one bullet. ``notices`` adds each resource's license notice
    text; ``license_texts`` (SPDX id -> text) appends one copy of each license.
    """
    if not entries:
        return ""
    lines = [f"# {title}", ""]
    if attribution:
        current_provider = None
        seen: set[str] = set()
        for entry in _sorted(entries):
            if entry["provider_label"] != current_provider:
                current_provider = entry["provider_label"]
                seen = set()
                if len(lines) > 2:
                    lines.append("")
                lines.append(f"## {entry['provider_name']}")
                lines.append("")
            bullet = render_attribution_bullet(entry)
            if bullet not in seen:
                seen.add(bullet)
                lines.append(bullet)
    notice_items = _notices(entries) if notices else []
    if notice_items:
        lines += ["", "## Notices", ""] if attribution else ["## Notices", ""]
        for heading, text in notice_items:
            lines += [f"### {heading}", "", text, ""]
        lines.pop()
    if license_texts is not None and len(license_texts) > 0:
        if len(lines) > 2:
            lines.append("")
        lines += ["## License Texts", ""]
        for spdx_id, text in license_texts.items():
            lines += [f"### {spdx_id}", "", "~~~~text", text, "~~~~", ""]
        lines.pop()
    return "\n".join(lines) + "\n"


def render_text(
    entries: list[dict[str, Any]],
    title: str = "Data Attribution",
    *,
    attribution: bool = True,
    notices: bool = False,
    license_texts: Mapping[str, str] | None = None,
) -> str:
    """Render entries as plain text, one block per resource.

    See ``render_markdown`` for ``notices`` and ``license_texts``.
    """
    if not entries:
        return ""
    blocks = [title, "=" * len(title)]
    for entry in _sorted(entries) if attribution else []:
        block = [
            "",
            _display_name(entry),
            f"  Provider: {entry['provider_name']}"
            + (f" <{entry['provider_url']}>" if entry.get("provider_url") else ""),
            f"  Resource: {entry['resource_name']}",
        ]
        license_display = entry.get("license_name") or entry.get("license_type")
        if license_display:
            block.append(
                f"  License:  {license_display}"
                + (f" <{entry['license_url']}>" if entry.get("license_url") else "")
            )
        if entry.get("coverage_description"):
            block.append(f"  Coverage: {entry['coverage_description']}")
        blocks.extend(block)
    notice_items = _notices(entries) if notices else []
    if notice_items:
        blocks += ["", "Notices", "-------"]
        for heading, text in notice_items:
            blocks += ["", heading, "", _plain_links(text)]
    if license_texts is not None and len(license_texts) > 0:
        blocks += ["", "License Texts", "-------------"]
        for spdx_id, text in license_texts.items():
            blocks += ["", spdx_id, "", text]
    return "\n".join(blocks) + "\n"


RENDERERS = {
    "md": render_markdown,
    "txt": render_text,
}
