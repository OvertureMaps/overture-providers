"""Typed, runtime-checked accessors for parsed JSON objects."""

from collections.abc import Mapping

JsonObject = Mapping[str, object]


def require_str(d: JsonObject, key: str) -> str:
    """Return ``d[key]``; ``KeyError`` if absent, ``TypeError`` if not a string."""
    value = d[key]
    if not isinstance(value, str):
        raise TypeError(f"{key!r} must be a string, got {type(value).__name__}")
    return value


def optional_str(d: JsonObject, key: str) -> str | None:
    """Return ``d[key]`` if present and not ``None``; ``TypeError`` if not a string."""
    return None if d.get(key) is None else require_str(d, key)


def optional_str_list(d: JsonObject, key: str) -> list[str]:
    """Return ``d[key]`` as a list of strings, or ``[]`` if absent or ``None``."""
    value = d.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise TypeError(f"{key!r} must be a list of strings")
    return [str(v) for v in value]


def optional_str_dict(d: JsonObject, key: str) -> dict[str, str]:
    """Return ``d[key]`` as a string-to-string dict, or ``{}`` if absent or ``None``."""
    obj = optional_object(d, key)
    return {k: require_str(obj, k) for k in obj}


def optional_object(d: JsonObject, key: str) -> JsonObject:
    """Return the nested object at ``d[key]``, or ``{}`` if absent or ``None``."""
    value = d.get(key)
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"{key!r} must be an object, got {type(value).__name__}")
    return {str(k): v for k, v in value.items()}
