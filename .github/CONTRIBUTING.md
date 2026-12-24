# Contributing

This is a monorepo: each directory under [`packages/`](../packages) with a `pyproject.toml` and a `tests/` directory is an independent, publishable Python package, managed with [`uv`](https://docs.astral.sh/uv/).

## Adding a new package

```bash
mkdir packages/my_package && cd packages/my_package
uv init --lib --name my-package
```

A package needs, at minimum:

- `pyproject.toml`: standard `uv`/setuptools project config.
- `.python-version`: the Python version used for this package.
- `my_package/`: the importable package.
- `tests/`: pytest suite (`testpaths = ["tests"]` in `pyproject.toml`).
- `README.md`: what it's for and how to use it.
- `LICENSE`: package-local copy of the repo-root license.

[`.github/workflows/test_python.yml`](workflows/test_python.yml) auto-discovers any directory under `packages/` matching that shape, so no workflow edits are required. [`.github/workflows/lint.yml`](workflows/lint.yml) covers the whole repo through the root `pyproject.toml` ruff config.

### Coverage floor

CI fails a package's tests if coverage drops below **95%**. Add `pytest-cov` as a dev dependency:

```toml
[project.optional-dependencies]
dev = ["pytest>=9.1.1", "pytest-cov>=7.0.0"]

[tool.coverage.run]
source = ["my_package"]
```

## Documentation

The [docs site](https://labs.overturemaps.org/overture-providers/) is built from docstrings and package READMEs, and publishes on merge to `main`. New modules in an existing package appear automatically. A new package needs:

- `docs/my_package.md` containing `{% include-markdown "../packages/my_package/README.md" %}`
- entries in `mkdocs.yml` under `nav`, `mkdocstrings.handlers.python.paths` and `api-autonav.modules`
- a link in both `docs/index.md` and `docs/reference/index.md`

README links must be absolute URLs, because the site and PyPI both render READMEs outside the repo. Ruff requires a docstring on every public module, class, method and function outside tests, so new code reaches the API reference documented. Don't list modules in a README: describe each module's scope in its docstring, which the API reference shows. Nested lists need a 4-space indent and a blank line before the first item. Preview from the repo root:

```bash
uv run --only-group docs mkdocs serve
```

## Releasing

Packages release automatically on merge to `main`; see [`PACKAGE_VERSIONING.md`](../docs/PACKAGE_VERSIONING.md). Use a Conventional Commits PR title (`fix:` = patch, `feat:` = minor). Copy the `dynamic = ["version"]`, `[tool.setuptools_scm]` and `[tool.semantic_release]` config from an existing package, and do the one-time PyPI trusted-publisher setup for new packages.

## Cross-package dependencies

Reference a sibling package by version range in `dependencies`, and add a `[tool.uv.sources]` path override so local dev resolves it from the checkout:

```toml
dependencies = ["my-other-package>=0.1.0"]

[tool.uv.sources]
my-other-package = { path = "../my_other_package" }
```

## Local development

```bash
cd packages/my_package
uv sync --extra dev
uv run pytest -v
uv run ruff format .
uv run ruff check .
```
