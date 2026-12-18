# overture-dataset-configs

[![PyPI](https://img.shields.io/pypi/v/overture-dataset-configs?color=4051CC&labelColor=001A39)](https://pypi.org/project/overture-dataset-configs/)
[![Test Python](https://github.com/OvertureMaps/overture-providers/actions/workflows/test_python.yml/badge.svg?branch=main)](https://github.com/OvertureMaps/overture-providers/actions/workflows/test_python.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-4051CC?labelColor=001A39)](https://github.com/OvertureMaps/overture-providers/blob/main/packages/overture_dataset_configs/pyproject.toml)

Dataset configs for Overture providers, the per-theme license policy and merge priority, and the classes that validate, load and render them.

```python
from overture_dataset_configs import load_config, provider_names
from overture_dataset_configs.dataset import Dataset
from overture_dataset_configs.license_policy import load_policy, load_priority

provider_names()  # ["alltheplaces", "birdeye", ...]
load_config("linz")  # raw dict from overture_dataset_configs/datasets/linz.json

ds = Dataset.from_name("osm", "planet")  # packaged configs by default
ds.dataset_id, ds.license_type, ds.download_url
ds.themes  # ["base", "buildings", "divisions", "transportation"]
ds.delivery  # Delivery(method="bucket", direction="pull", auth="none", ...) or None
Dataset.for_theme("places")  # every packaged resource that feeds places

load_policy().allowed("places")  # {"CDLA-Permissive-2.0", ...}
load_priority().license_rank("places", "Apache-2.0")  # 1; lower ranks win a merge
```

Called without a path or `datasets_dir`, these loaders read the packaged files through `importlib.resources`, so they also work when the package is imported from a zip, as Glue ships pure-Python dependencies. `DATASETS_DIR`, `POLICY_FILE` and `PRIORITY_FILE` are filesystem paths and don't exist inside a zip.

`Dataset` validates a config file against the `schema` models when it loads, so an invalid or partial file raises `pydantic.ValidationError`. Its sections are the typed models: `ds.collection` is a `schema.Collection`, `ds.license` a `schema.License | None`, `ds.coverage` a `schema.Coverage`, and `ds.delivery` the resolved `schema.Delivery | None`. `ds.provider_data` and `ds.resource_data` return new dicts holding only the keys the file sets, for bundle metadata.

| Module | Scope |
| --- | --- |
| `dataset` | `Dataset`: one provider/resource config, validated against the `schema` models on load. |
| `schema` | Strict pydantic models for the config files; `python -m overture_dataset_configs.schema <files>` validates from the shell. |
| `license_policy` | `LicensePolicy` and `LicensePriority`: validating and querying the per-theme license allowlist and merge ranks. |
| `attribution` | Flattening configs into license entries and rendering them as Markdown or plain text. |
| `spdx` | Fetching canonical SPDX license texts from a pinned `license-list-data` release. |
| `adapters` | Source adapters: one class per fetch strategy, and loaders that pick one for each dataset/theme combination. |
| `cli` | The `overture-datasets` command. |
| `artifacts` | The `license.json` and `attribution.mdx` bundle artifacts, built on overture-core's `MetadataArtifact`. |
| `provenance` | Builds the `provider` and `resource` metadata sections overture-core records for a bundle's inputs. |

## Command line

Installing the package adds an `overture-datasets` command:

```bash
overture-datasets validate 'path/to/datasets/*.json' --policy path/to/license_policy.json
overture-datasets parse -d path/to/datasets acme:planet
overture-datasets license -d path/to/datasets acme globex -o ATTRIBUTION.md
overture-datasets policy check --policy path/to/license_policy.json --theme places -d path/to/datasets
```

Run `overture-datasets --help` for exit codes, and `overture-datasets <command> --help` for each command's flags.

## Bundle artifacts and provenance

This package depends on overture-core. Importing it registers nothing; call `register_artifacts()` before running overture-core's `ARTIFACT_REGISTRY`, and pass a resolver where a bundle records its inputs:

```python
from overture_core.artifacts import ARTIFACT_REGISTRY
from overture_dataset_configs.artifacts import register_artifacts
from overture_dataset_configs.provenance import provenance_resolver

register_artifacts()  # license, then attribution; repeat calls are no-ops
for artifact in ARTIFACT_REGISTRY.values():
    artifact.generate(metadata, bundle_uri)

# Or provenance_resolver(datasets_dir) for a custom directory.
bundle.initialize(..., provenance_resolver=provenance_resolver())
```

`provenance_sections(dataset)` returns the same `provider` and `resource` sections for a single `Dataset`, for `initialize(provenance=...)`.

## Address source adapters

```python
import datetime

from overture_dataset_configs.adapters.addresses import (
    fetch_all_oa_jobs,
    load_http_resources,
    load_oa_resources,
)
from overture_dataset_configs.dataset import DATASETS_DIR, Dataset

datasets = [d for p in DATASETS_DIR.glob("*.json") for d in Dataset.all_from_file(p)]
load_oa_resources(datasets)  # [OAResourceConfig, ...], one per open_addresses resource
fetch_all_oa_jobs("https://batch.openaddresses.io/api")  # {source: latest job id}

for source in load_http_resources(datasets):  # one HttpSource per HTTP resource
    plan = source.plan(datetime.date.today())
    plan.strategy, plan.url or plan.api_url, plan.version, plan.filename
```

Every HTTP adapter subclasses `HttpSource` and implements `plan`, which returns a `CollectPlan`: the strategy, the URL to download (or, for `http_signed_api`, the API that issues a short-lived signed URL at download time), the version and the destination filename.

Versions are `YYYYMMDD`. An adapter takes the version from its source when the source publishes one, and falls back to the run date otherwise. ČÚZK picks the newest monthly file published as of the run date, so a backfill collects the file that was current then.

Loaders choose a class by provider label, or by provider and resource label for providers that also publish non-address resources. `strategies.py` holds the fetch strategies several providers share; a provider whose source needs its own logic gets its own module, as `cuzk.py`, `gurs.py` and `us_dot_nad.py` do. A new address provider needs an entry in `loaders.py`, plus an `HttpSource` subclass in its own module when no shared strategy fits.

## Concepts

- **Provider**: an organization Overture takes data from, such as Land Information New Zealand.
- **Dataset** (a `resources` entry): one licensed collection of data from a provider, such as a single layer or file set. A provider can have many datasets, and each has its own license, coverage and refresh cadence.
- **License policy**: per theme, the license identifiers Overture accepts. Every dataset's license type should appear in it.
- **License priority**: for themes that merge one feature from several sources (`places`), a rank per license; when sources conflict, the lower rank wins. Every resource feeding such a theme needs a ranked license, and every ranked license must be in the theme's allowlist.
- **Themes**: the Overture themes a dataset feeds: `addresses`, `base`, `buildings`, `divisions`, `places` or `transportation`.

For how themes, attribution, and licensing work across Overture data, see the [Overture documentation](https://docs.overturemaps.org/): the [schema](https://docs.overturemaps.org/schema/) for themes, and the [attribution page](https://docs.overturemaps.org/attribution/) for the terms published with each release.

Each file in [`overture_dataset_configs/datasets`](https://github.com/OvertureMaps/overture-providers/tree/main/packages/overture_dataset_configs/overture_dataset_configs/datasets) describes one provider and its datasets. Files are named `<provider_label>.json` and looked up by file stem. The field reference is [`schema.py`](https://github.com/OvertureMaps/overture-providers/blob/main/packages/overture_dataset_configs/overture_dataset_configs/schema.py), which also rejects unknown keys.

### Themes

`themes` is an optional list of the themes a dataset feeds. Set it at the top of a file, next to `provider` and `resources`, to cover every resource. A resource can set its own `themes`, which replaces the file-level list for that resource. A list must have at least one theme and no duplicates. Trimmed to the relevant keys:

```json
{
  "provider": { "label": "acme" },
  "themes": ["buildings"],
  "resources": [
    { "label": "footprints" },
    { "label": "roads", "themes": ["transportation"] }
  ]
}
```

Here `footprints` feeds `buildings` and `roads` feeds only `transportation`. `Dataset.themes` returns this resolved list, or `[]` if neither level sets it, and `Dataset.for_theme()` loads every resource that feeds a theme.

### License names

`collection.license.type` is an SPDX id, or a `LicenseRef-*` id for a license that isn't on the [SPDX License List](https://spdx.org/licenses/). The pipeline writes it to each feature's `sources` and checks it against the license policy. For a `LicenseRef-*` license, also set `name` to what the publisher calls it. Attribution output shows `name` when it's set and `type` otherwise.

```json
"license": {
    "type": "LicenseRef-Proprietary",
    "name": "Open Government Licence – Yukon"
}
```

Leave `name` out for SPDX licenses. If a source's terms have no name, add it to `UNNAMED_LICENSES` in `tests/test_semantics.py`.

### License notices

Set `collection.license.notice` only when a license requires a copyright, change or NOTICE statement next to the attribution, as Apache-2.0 does for Foursquare. Markdown links are allowed. Don't repeat the license itself, because attribution output already shows it. `text` is separate: it holds the license terms or summary for the `## Notices` section.

### Delivery

`collection.delivery` records how a dataset's raw data reaches Overture. It is descriptive only; the pipeline still collects from `data_download` and `api`. Every field is optional, so leave a value out rather than guess, but the object can't be empty.

| Field | Values | Meaning |
| --- | --- | --- |
| `method` | `api`, `bucket`, `file_download` | `api`: we call a service to query or export the data, or to get a short-lived download link. `bucket`: an S3 object copy or read. `file_download`: a static file over HTTP or from Hugging Face. |
| `direction` | `pull`, `push` | `pull`: we fetch from the provider. `push`: the provider drops data into our bucket. |
| `auth` | `none`, `iam`, `api_key` | What our side needs to get the data. `iam` covers AWS credentials, such as a cross-account bucket policy or a requester-pays bucket. `api_key` covers API keys and access tokens. Never put secret names or values here. |
| `trigger` | `scheduled`, `manual` | `scheduled`: an Airflow schedule fetches or checks for new data. `manual`: a person runs a DAG or downloads or uploads the files. |
| `formats` | `csv`, `geojson`, `gpkg`, `json`, `osm_pbf`, `parquet`, `shapefile`, `tsv`, `xlsx` | File formats of the raw data as delivered, ignoring compression and ZIP archives. `json` and `geojson` cover one document per file or one record per line. |

```json
"delivery": {
    "method": "bucket",
    "direction": "push",
    "auth": "iam",
    "trigger": "scheduled",
    "formats": ["parquet"]
}
```

Like `themes`, `delivery` can also be set at the top of a file as the default for every resource whose `collection` sets none. A resource's value replaces the file-level one whole; fields aren't merged. `Dataset.delivery` returns the resolved `Delivery`, or `None` if neither level sets it.

These fields, with the endpoint in `data_download` (`url` and `endpoint`) or `api.url` and the provider's update cadence in `refresh_schedule.frequency`, cover the ingest catalog fields in [omf_staff#52](https://github.com/OvertureMaps/omf_staff/issues/52). The allowed cadences are listed in `FREQUENCIES` in `schema.py`; `Biweekly` means every two weeks. Regular cadences have nominal intervals in `FREQUENCY_INTERVAL_DAYS` and staleness limits via `RefreshSchedule.max_age_days` and `max_age_days_for()`.

## Contributing

1. Edit or add a file, then run `uv sync --extra dev` and `uv run pytest` from this directory. The tests validate every file against the schema, plus semantic checks (license ids and URLs, attribution, URL pairs), and render the attribution output (Markdown and text).
2. A new field needs a matching change to `schema.py` in the same PR.
3. Provider and resource labels feed dataset IDs and S3 paths, so don't rename them.
4. Set `themes` on new datasets. The tests fail for a resource with no themes unless it is listed in `UNTAGGED` in `tests/test_configs.py`.
5. Set the `delivery` fields you can verify against the provider or the collecting DAG, and leave the rest out.
