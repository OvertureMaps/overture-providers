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
    assert prio.unallowed(load_policy(POLICY_FILE)) == {}


def test_every_ranked_theme_license_has_a_rank():
    """Each resource feeding a ranked theme must carry a license with a rank."""
    prio = load_priority(PRIORITY_FILE)
    missing = []
    for theme in prio.themes:
        ranks = prio.ranks(theme)
        for name in provider_names():
            doc = load_config(name)
            for r in doc["resources"]:
                if theme not in (r.get("themes") or doc.get("themes", [])):
                    continue
                lic = (r["collection"]["license"] or {}).get("type")
                if lic not in ranks:
                    missing.append((theme, name, r["label"], lic))
    assert missing == []
