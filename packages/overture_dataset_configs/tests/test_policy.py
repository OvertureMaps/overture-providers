import re

import pytest
from license_expression import get_spdx_licensing
from overture_dataset_configs.license_policy import (
    POLICY_FILE,
    PRIORITY_FILE,
    load_policy,
    load_priority,
)
from overture_dataset_configs import (
    load_config,
    load_license_policy,
    load_license_priority,
    provider_names,
)


def test_policy_is_valid():
    policy = load_policy(POLICY_FILE)
    assert policy.root == load_license_policy()
    assert policy.themes


def test_every_config_license_is_in_some_theme_allowlist():
    policy = load_policy(POLICY_FILE)
    entries = [
        {
            "provider_label": name,
            "resource_label": r["label"],
            "license_type": r["collection"]["license"]["type"],
        }
        for name in provider_names()
        for r in load_config(name)["resources"]
        if r["collection"]["license"]
    ]
    assert entries
    assert policy.unlisted_licenses(entries) == {}


def test_load_policy_defaults_to_packaged_file():
    assert load_policy() == load_policy(POLICY_FILE)


def test_priority_is_valid_and_allowed():
    prio = load_priority(PRIORITY_FILE)
    assert prio.root == load_license_priority()
    assert load_priority() == prio
    assert prio.not_in_policy(load_policy(POLICY_FILE)) == {}


def test_every_ranked_theme_license_has_a_rank():
    """Each resource feeding a ranked theme must carry a license with a rank."""
    prio = load_priority(PRIORITY_FILE)
    missing = []
    for theme in prio.themes:
        ranks = prio.theme_ranks(theme)
        for name in provider_names():
            doc = load_config(name)
            for r in doc["resources"]:
                if theme not in (r.get("themes") or doc.get("themes", [])):
                    continue
                lic = (r["collection"]["license"] or {}).get("type")
                if lic not in ranks:
                    missing.append((theme, name, r["label"], lic))
    assert missing == []


SPDX = get_spdx_licensing()


def _policy_and_priority_licenses():
    policy = load_policy(POLICY_FILE)
    prio = load_priority(PRIORITY_FILE)
    ids = {("license_policy.json", lic) for lic in policy.all_licenses}
    for theme in prio.themes:
        ids |= {("license_priority.json", lic) for lic in prio.theme_ranks(theme)}
    return sorted(ids)


@pytest.mark.parametrize(
    ("file", "license_id"),
    _policy_and_priority_licenses(),
    ids=lambda v: v,
)
def test_policy_license_is_spdx_or_licenseref(file, license_id):
    """Every license in the allowlist and the priority file is a real id.

    Config licenses are checked in ``test_semantics``, but nothing else checks
    these files: a typo in both would pass every other test and never match.
    """
    if license_id.startswith("LicenseRef-"):
        assert re.fullmatch(r"LicenseRef-[A-Za-z0-9.-]+", license_id), file
    else:
        info = SPDX.validate(license_id)
        assert not info.errors and not info.invalid_symbols, (file, license_id)
