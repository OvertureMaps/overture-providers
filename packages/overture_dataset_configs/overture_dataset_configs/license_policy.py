"""Pydantic schemas for the per-theme license allowlist and merge priority files.

The allowlist maps each released theme to the license identifiers (SPDX or
``LicenseRef-*``) its inputs are allowed to carry:

    {"base": ["ODbL-1.0", "CC-BY-4.0"], "places": ["CDLA-Permissive-2.0"]}

The priority file ranks licenses for themes that merge one feature from several
sources; a lower rank is preferred:

    {"places": {"CDLA-Permissive-2.0": 0, "CC0-1.0": 0, "Apache-2.0": 1}}

``load_policy`` and ``load_priority`` read the files shipped in this package
unless given a path.
"""

from __future__ import annotations

import json
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Annotated, Any, Iterable, Mapping

from pydantic import Field, RootModel, model_validator

from overture_dataset_configs.schema import LABEL_PATTERN

# SPDX short identifiers and LicenseRef-* strings: letters, digits, '.', '-', '+'.
LICENSE_ID_PATTERN = r"^[A-Za-z0-9.+-]+$"

LicenseId = Annotated[str, Field(pattern=LICENSE_ID_PATTERN)]
ThemeLabel = Annotated[str, Field(pattern=LABEL_PATTERN)]


class LicensePolicy(
    RootModel[dict[ThemeLabel, Annotated[list[LicenseId], Field(min_length=1)]]]
):
    """Theme -> allowed license identifiers."""

    @model_validator(mode="after")
    def _unique_per_theme(self) -> LicensePolicy:
        for theme, licenses in self.root.items():
            dupes = sorted({x for x in licenses if licenses.count(x) > 1})
            if dupes:
                raise ValueError(f"theme '{theme}' lists duplicate licenses: {dupes}")
        return self

    @property
    def themes(self) -> list[str]:
        """Sorted themes the policy lists."""
        return sorted(self.root)

    @property
    def all_licenses(self) -> set[str]:
        """Licenses allowed under at least one theme."""
        return {lic for licenses in self.root.values() for lic in licenses}

    def allowed(self, theme: str) -> set[str]:
        """Licenses allowed for *theme*; raises ``KeyError`` for an unknown theme."""
        if theme not in self.root:
            raise KeyError(f"unknown theme '{theme}'; known themes: {self.themes}")
        return set(self.root[theme])

    def is_allowed(self, theme: str, license_type: str | None) -> bool:
        """Whether *license_type* is allowed under *theme*.

        An empty or ``None`` license is never allowed. A non-empty license
        raises ``KeyError`` for an unknown theme.
        """
        return bool(license_type) and license_type in self.allowed(theme)

    def violations(
        self, theme: str, entries: Iterable[Mapping[str, Any]]
    ) -> list[tuple[str, str]]:
        """``(dataset_id, license_type)`` for every license entry not allowed under *theme*.

        *entries* are license-entry dicts (see ``overture_dataset_configs.attribution``).
        """
        allowed = self.allowed(theme)
        return [
            (_dataset_id(e), e.get("license_type") or "")
            for e in entries
            if (e.get("license_type") or "") not in allowed
        ]

    def unlisted_licenses(
        self, entries: Iterable[Mapping[str, Any]]
    ) -> dict[str, list[str]]:
        """License ids used by *entries* that appear under no theme, with the dataset_ids using them."""
        known = self.all_licenses
        out: dict[str, list[str]] = {}
        for e in entries:
            lic = e.get("license_type") or ""
            if lic and lic not in known:
                out.setdefault(lic, []).append(_dataset_id(e))
        return out


def _dataset_id(entry: Mapping[str, Any]) -> str:
    return f"{entry.get('provider_label', '')}_{entry.get('resource_label', '')}"


class LicensePriority(
    RootModel[
        dict[
            ThemeLabel,
            Annotated[
                dict[LicenseId, Annotated[int, Field(ge=0, strict=True)]],
                Field(min_length=1),
            ],
        ]
    ]
):
    """Theme -> license identifier -> merge rank; a lower rank is preferred.

    Licenses that share a rank are equally preferred. Used where a theme merges
    the same feature from several sources and keeps the most permissive license.
    """

    @property
    def themes(self) -> list[str]:
        """Sorted themes that rank licenses."""
        return sorted(self.root)

    def theme_ranks(self, theme: str) -> dict[str, int]:
        """License -> rank for *theme*; raises ``KeyError`` for an unknown theme."""
        if theme not in self.root:
            raise KeyError(f"unknown theme '{theme}'; known themes: {self.themes}")
        return dict(self.root[theme])

    def license_rank(self, theme: str, license_type: str) -> int:
        """Rank of *license_type* under *theme*; raises ``KeyError`` if it has none."""
        ranks = self.theme_ranks(theme)
        if license_type not in ranks:
            raise KeyError(
                f"license '{license_type}' has no rank under theme '{theme}'"
            )
        return ranks[license_type]

    def not_in_policy(self, policy: LicensePolicy) -> dict[str, list[str]]:
        """Ranked licenses that *policy* does not allow for their theme, by theme."""
        out: dict[str, list[str]] = {}
        for theme, ranks in self.root.items():
            allowed = policy.allowed(theme)
            bad = sorted(lic for lic in ranks if lic not in allowed)
            if bad:
                out[theme] = bad
        return out


# Filesystem paths of the packaged files. The loaders read the packaged files
# through ``importlib.resources`` when no path is given, so they also work when
# the package is imported from a zip (as Glue ships pure-Python dependencies).
POLICY_FILE = Path(__file__).parent / "license_policy.json"
PRIORITY_FILE = Path(__file__).parent / "license_priority.json"


def _read_json(path: str | Path | None, default: str) -> tuple[str, Any]:
    """Parse *path*, or the packaged file *default* when *path* is not given."""
    source: Path | Traversable = (
        files("overture_dataset_configs") / default if path is None else Path(path)
    )
    return source.name, json.loads(source.read_text(encoding="utf-8"))


def load_policy(path: str | Path | None = None) -> LicensePolicy:
    """Load and validate a license policy file, by default the packaged one.

    Raises ``OSError`` if the file can't be read and ``ValueError`` if its content is invalid.
    """
    name, data = _read_json(path, POLICY_FILE.name)
    if not isinstance(data, dict):
        raise ValueError(
            f"{name}: top level must be a JSON object of theme -> licenses"
        )
    return LicensePolicy.model_validate(data)


def load_priority(path: str | Path | None = None) -> LicensePriority:
    """Load and validate a license priority file, by default the packaged one.

    Raises ``OSError`` if the file can't be read and ``ValueError`` if its content is invalid.
    """
    name, data = _read_json(path, PRIORITY_FILE.name)
    if not isinstance(data, dict):
        raise ValueError(
            f"{name}: top level must be a JSON object of theme -> license ranks"
        )
    return LicensePriority.model_validate(data)
