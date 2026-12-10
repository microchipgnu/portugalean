"""A small JSON Schema checker, enough for the schemas in ``schemas/``.

Supports ``type`` (one name or a list), ``required``, ``properties``,
``additionalProperties: false``, ``enum``, ``pattern``, ``items`` and ``minimum``.
It exists so that the pipeline has no dependency to install; the schema files are
ordinary JSON Schema and any full validator reads them too.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from ptlaw import paths

_TYPES = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
}


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    return json.loads((paths.SCHEMAS_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))


def errors(value, schema: dict, where: str = "$") -> list[str]:
    """Every way ``value`` departs from ``schema``; empty when it conforms."""
    found: list[str] = []
    types = schema.get("type")
    if types is not None:
        names = [types] if isinstance(types, str) else types
        if not any(_TYPES[name](value) for name in names):
            return [f"{where}: expected {' or '.join(names)}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{where}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, str) and "pattern" in schema and re.search(schema["pattern"], value) is None:
        found.append(f"{where}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and "minimum" in schema and value < schema["minimum"]:
        found.append(f"{where}: {value} is below {schema['minimum']}")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        found += [f"{where}: missing {key!r}" for key in schema.get("required", []) if key not in value]
        if schema.get("additionalProperties") is False:
            found += [f"{where}: unexpected {key!r}" for key in value if key not in properties]
        for key, sub in properties.items():
            if key in value:
                found += errors(value[key], sub, f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            found += errors(item, schema["items"], f"{where}[{index}]")
    return found


def check(value, name: str, where: str = "$") -> None:
    found = errors(value, load(name), where)
    if found:
        raise ValueError(f"{name} schema: " + "; ".join(found[:5]) + (f" (+{len(found) - 5} more)" if len(found) > 5 else ""))
