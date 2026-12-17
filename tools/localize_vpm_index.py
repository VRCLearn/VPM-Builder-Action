"""Validate listing and package metadata directly from source JSON."""

from collections import Counter
import json
import re


LISTING_FIELDS = ("name", "description")
PACKAGE_FIELDS = ("displayName", "description")
# BCP 47 language-tag syntax with the optional region made mandatory.
LANGUAGE_TAG = re.compile(
    r"(?:[a-z]{2,3}(?:-[a-z]{3}){0,3}|[a-z]{4,8})"
    r"(?:-[a-z]{4})?"
    r"-(?:[a-z]{2}|[0-9]{3})"
    r"(?P<variants>(?:-(?:[a-z0-9]{5,8}|[0-9][a-z0-9]{3}))*)"
    r"(?P<extensions>(?:-[0-9a-wy-z](?:-[a-z0-9]{2,8})+)*)"
    r"(?:-x(?:-[a-z0-9]{1,8})+)?",
    re.ASCII | re.IGNORECASE,
)


class JsonObject(dict):
    def __init__(self, pairs):
        super().__init__(pairs)
        self.duplicates = [key for key, count in Counter(key for key, _ in pairs).items() if count > 1]


def require_object(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def read_object(path):
    try:
        return require_object(json.loads(path.read_bytes(), object_pairs_hook=JsonObject), str(path))
    except (json.JSONDecodeError, UnicodeError) as error:
        raise ValueError(f"{path}: {error}") from error


def valid_language_tag(tag):
    match = LANGUAGE_TAG.fullmatch(tag)
    if not match:
        return False
    variants = match["variants"].lower().split("-")[1:]
    extensions = re.findall(r"-(\w)(?=-)", match["extensions"].lower(), re.ASCII)
    return len(variants) == len(set(variants)) and len(extensions) == len(set(extensions))


def validate_localizations(record, label, fields):
    if "localizations" not in record:
        return {}
    path = f"{label}.localizations"
    if "localizations" in getattr(record, "duplicates", ()):
        raise ValueError(f"{path} is duplicated")
    localizations = require_object(record["localizations"], path)
    if duplicates := getattr(localizations, "duplicates", ()):
        raise ValueError(f"{path}.{duplicates[0]} is duplicated")
    seen = {}
    for tag, display_fields in localizations.items():
        if not valid_language_tag(tag):
            raise ValueError(f"{path}.{tag} must use a valid BCP 47 tag containing language and region")
        key = tag.lower()
        if key in seen:
            raise ValueError(f"{path}.{tag} duplicates {seen[key]}")
        seen[key] = tag
        values = require_object(display_fields, f"{path}.{tag}")
        if not values:
            raise ValueError(f"{path}.{tag} must provide at least one display field")
        if duplicates := getattr(values, "duplicates", ()):
            raise ValueError(f"{path}.{tag}.{duplicates[0]} is duplicated")
        for field, value in values.items():
            if field not in fields:
                raise ValueError(f"{path}.{tag}.{field} is unsupported (allowed: {', '.join(fields)})")
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{path}.{tag}.{field} must be a nonblank string")
    return localizations


def listing_metadata(index, source, source_label="source.json"):
    if "description" in source:
        description = source["description"]
        if not isinstance(description, str):
            raise ValueError(f"{source_label}.description must be a string")
        index["description"] = description
    else:
        index.pop("description", None)
    localizations = validate_localizations(source, source_label, LISTING_FIELDS)
    if localizations:
        index["localizations"] = localizations
    else:
        index.pop("localizations", None)
