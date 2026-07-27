"""Generates the catalog block that goes into PLANNING_PROMPT.

Each tool publishes its name + a one-line summary + its arg signature. We
keep this dynamic (vs. hardcoded into the prompt string) so new tools
added to the registry get advertised automatically.

The signature is rendered as compact prose rather than raw JSON schema.
Dumping ``model_json_schema()`` verbatim costs roughly 3x more tokens for
the same information: every optional field expands to an
``anyOf: [{...}, {"type": "null"}]`` union, and every field carries a
``title`` that just restates its own name. With 20+ tools that noise
crowds the planner's attention budget on a prompt sent once per planning
round, up to 5 rounds a turn.
"""

from __future__ import annotations

from typing import Any

from app.agent.tool_registry import REGISTRY

# JSON-schema type names → the shorter names the prompt uses.
_TYPE_NAMES = {
    "string": "str",
    "integer": "int",
    "number": "number",
    "boolean": "bool",
    "array": "list",
    "object": "object",
}


def render_catalog() -> str:
    """Return the human-formatted tool catalog string."""
    parts: list[str] = []
    for name, spec in REGISTRY.items():
        schema = spec.args_model.model_json_schema()
        properties: dict[str, Any] = schema.get("properties", {})
        required = set(schema.get("required", []))
        lines = [f"- {name}: {spec.summary}"]
        if not properties:
            lines.append("  args: none")
        else:
            lines.append("  args:")
            for field, prop in properties.items():
                lines.append(f"    {_render_field(field, prop, field in required)}")
        parts.append("\n".join(lines))
    return "\n".join(parts)


def _render_field(name: str, prop: dict[str, Any], is_required: bool) -> str:
    """One line: ``name (type, required|optional, facets): description``."""
    resolved = _unwrap_nullable(prop)
    facets: list[str] = [_type_name(resolved)]
    facets.append("required" if is_required else "optional")

    default = prop.get("default", resolved.get("default"))
    if not is_required and default is not None:
        facets.append(f"default {default}")

    enum = resolved.get("enum")
    if enum:
        facets.append("one of " + "|".join(str(v) for v in enum))

    lo = resolved.get("minimum", resolved.get("exclusiveMinimum"))
    hi = resolved.get("maximum", resolved.get("exclusiveMaximum"))
    if lo is not None and hi is not None:
        facets.append(f"range {lo}..{hi}")
    elif lo is not None:
        facets.append(f"min {lo}")
    elif hi is not None:
        facets.append(f"max {hi}")

    pattern = resolved.get("pattern")
    if pattern:
        facets.append(f"pattern {pattern}")

    line = f"{name} ({', '.join(facets)})"
    description = prop.get("description") or resolved.get("description")
    return f"{line}: {description}" if description else line


def _unwrap_nullable(prop: dict[str, Any]) -> dict[str, Any]:
    """``str | None`` renders as ``anyOf: [{str}, {null}]``. Collapse it to
    the meaningful branch — optionality is already carried by the
    required/optional facet."""
    any_of = prop.get("anyOf")
    if not any_of:
        return prop
    non_null = [b for b in any_of if b.get("type") != "null"]
    return non_null[0] if len(non_null) == 1 else prop


def _type_name(prop: dict[str, Any]) -> str:
    fmt = prop.get("format")
    if isinstance(fmt, str) and fmt in {"date", "date-time", "uuid"}:
        return fmt
    raw = prop.get("type")
    if isinstance(raw, str):
        return _TYPE_NAMES.get(raw, raw)
    # Unions we couldn't collapse (rare) — let the planner see the options.
    if prop.get("anyOf"):
        return "|".join(_type_name(b) for b in prop["anyOf"] if b.get("type") != "null")
    return "any"
