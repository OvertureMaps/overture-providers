"""The default loaders must work when the package is imported from a zip.

Glue ships pure-Python dependencies in an ``--extra-py-files`` zip, where a
path built from ``Path(__file__)`` doesn't exist (overture-providers#80).
"""

import subprocess
import sys
import zipfile
from pathlib import Path

import overture_dataset_configs

SCRIPT = """
import sys
sys.path.insert(0, sys.argv[1])
import overture_dataset_configs as o
assert ".zip" in o.__file__, o.__file__
from overture_dataset_configs.dataset import Dataset
from overture_dataset_configs.license_policy import load_policy, load_priority
from overture_dataset_configs.provenance import provenance_resolver

assert o.provider_names()
assert o.load_config("osm")
assert o.load_license_policy() == load_policy().root
assert o.load_license_priority() == load_priority().root
assert Dataset.from_name("osm", "planet").dataset_id == "osm_planet"
assert Dataset.for_theme("places")
assert provenance_resolver()("osm", "planet")
print("ok")
"""


def test_default_loaders_work_from_a_zip(tmp_path):
    package_dir = Path(overture_dataset_configs.__file__).parent
    deps_zip = tmp_path / "deps.zip"
    with zipfile.ZipFile(deps_zip, "w") as zf:
        for path in package_dir.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                zf.write(path, path.relative_to(package_dir.parent))

    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(deps_zip)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
