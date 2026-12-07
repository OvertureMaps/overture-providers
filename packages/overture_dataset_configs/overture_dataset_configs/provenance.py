"""Bundle provenance built from dataset configs.

overture-core records where an input came from in bundle metadata but does not
read dataset configs. These helpers supply the ``provider`` and ``resource``
sections it expects, as ``Provenance`` values or as a ``ProvenanceResolver``
for ``initialize(provenance_resolver=...)``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from overture_core.bundle.metadata import Provenance, ProvenanceResolver
from overture_dataset_configs.dataset import DATASETS_DIR, Dataset


def provenance_sections(dataset: Dataset) -> Provenance:
    """``provider`` and ``resource`` metadata sections for *dataset*.

    License artifacts credit any metadata dict that carries both. The input's
    version is not added here; overture-core adds it when it applies a resolver.
    """
    # overture-core types both sections as ``dict[str, Any]``.
    return {
        "provider": cast("dict[str, Any]", dataset.provider_data),
        "resource": cast("dict[str, Any]", dataset.resource_data),
    }


def provenance_resolver(
    datasets_dir: str | Path = DATASETS_DIR,
) -> ProvenanceResolver:
    """Return a resolver that looks up ``(provider, resource)`` in *datasets_dir*.

    The default is the configs packaged with this distribution. The resolver
    raises ``FileNotFoundError`` or ``KeyError`` for an unknown provider or
    resource; overture-core logs that as a warning and skips the input.
    """

    def resolve(provider: str, resource: str) -> Provenance:
        return provenance_sections(Dataset.from_name(provider, resource, datasets_dir))

    return resolve
