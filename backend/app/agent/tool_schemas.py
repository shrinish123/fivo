"""Registry tools as compact OpenAI-style ``tools`` definitions.

Groq renders these into the model's prompt on every call, so every byte
here is paid for on every round. Pydantic's raw JSON schema is noisy:
a ``title`` restating each field name, ``anyOf [T, null]`` for every
optional field, ``default: null`` and length bounds. None of that helps
the model pick or fill a tool, and the args are validated by the pydantic
model when the tool runs anyway, so it is stripped here.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import cache
from typing import Any

from app.agent.tool_registry import REGISTRY

_DROP = {"title", "minLength", "maxLength", "pattern"}


def _compact(prop: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    ref = prop.get("$ref")
    if ref:
        # A nested model (the items of propose_create_transaction): written
        # out in place, since only ``properties`` is sent, not ``$defs``.
        prop = {**defs[ref.rsplit("/", 1)[-1]], **{k: v for k, v in prop.items() if k != "$ref"}}
    any_of = prop.get("anyOf")
    if any_of:
        non_null = [b for b in any_of if b.get("type") != "null"]
        if len(non_null) == 1:
            merged = {**{k: v for k, v in prop.items() if k != "anyOf"}, **non_null[0]}
            out = _compact(merged, defs)
            # Keep null legal: Groq validates tool calls against this
            # schema and rejects `"month": null` for a plain string, while
            # the pydantic model accepts it as "not given".
            if isinstance(out.get("type"), str) and len(non_null) < len(any_of):
                out["type"] = [out["type"], "null"]
            return out
    out = {k: v for k, v in prop.items() if k not in _DROP}
    if out.get("default", "x") is None:
        del out["default"]
    if "items" in out and isinstance(out["items"], dict):
        out["items"] = _compact(out["items"], defs)
    if isinstance(out.get("properties"), dict):
        out["properties"] = {k: _compact(v, defs) for k, v in out["properties"].items()}
    return out


@cache
def tool_definition(name: str) -> dict[str, Any]:
    spec = REGISTRY[name]
    schema = spec.args_model.model_json_schema()
    defs = schema.get("$defs", {})
    params: dict[str, Any] = {
        "type": "object",
        "properties": {k: _compact(v, defs) for k, v in schema.get("properties", {}).items()},
    }
    if schema.get("required"):
        params["required"] = schema["required"]
    return {
        "type": "function",
        "function": {"name": name, "description": spec.summary, "parameters": params},
    }


def tool_definitions(names: Iterable[str] | None = None) -> list[dict[str, Any]]:
    return [tool_definition(n) for n in (names if names is not None else REGISTRY)]
