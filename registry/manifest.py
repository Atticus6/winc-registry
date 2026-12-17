"""Validate the plugin metadata required by Winc Registry."""

import json

from jsonschema import Draft202012Validator

from . import ROOT

SCHEMA = json.loads((ROOT / "schemas/plugin.schema.json").read_bytes())
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA)


def parse_manifest(data):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate manifest key — {key}")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"Invalid JSON value — {value}")

    return json.loads(data, object_pairs_hook=unique_keys, parse_constant=invalid_constant)


def ensure_supported(manifest):
    if not isinstance(manifest, dict):
        raise TypeError("Invalid plugin manifest")
    if type(manifest.get("manifestVersion")) is not int or manifest["manifestVersion"] != 1:
        raise ValueError("Unsupported manifest version")
    kind = manifest.get("type")
    if kind not in ("declarative", "code"):
        raise ValueError("Invalid plugin type")
    if kind == "code":
        if not isinstance(manifest.get("main"), dict):
            raise ValueError("Code plugin requires main")
        raise ValueError("Registry v1 accepts declarative plugins only")
    if "main" in manifest:
        raise ValueError("Declarative plugin cannot declare main")


def validate_manifest(manifest):
    ensure_supported(manifest)
    error = next(VALIDATOR.iter_errors(manifest), None)
    if error:
        raise ValueError(f"Invalid plugin manifest — {error.json_path}: {error.message}")
