"""Summarise ``llm_usage`` records: where the Groq tokens go.

Reads a JSONL file written via ``LLM_USAGE_FILE``, or any log dump that
contains ``llm_usage {...}`` lines (e.g. Render logs), and prints:

1. totals by route, 2. by caller and model, 3. the heaviest requests
(one agent turn = one request), 4. which part of the prompt the input
tokens went to, 5. calls that failed or were retried.

    python scripts/llm_usage_report.py usage.jsonl
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from typing import Any


def load(path: str) -> list[dict[str, Any]]:
    recs = []
    with open(path) as f:
        for line in f:
            i = line.find("{")
            if i < 0 or ("llm_usage" not in line and i != 0):
                continue
            try:
                recs.append(json.loads(line[i:]))
            except json.JSONDecodeError:
                continue
    return recs


def n(v: Any) -> int:
    return int(v or 0)


def table(title: str, header: list[str], rows: list[list[Any]]) -> None:
    print(f"\n## {title}\n")
    widths = [max(len(str(x)) for x in col) for col in zip(header, *rows, strict=False)]
    fmt = "  ".join(f"{{:<{w}}}" if i == 0 else f"{{:>{w}}}" for i, w in enumerate(widths))
    print(fmt.format(*header))
    for r in rows:
        print(fmt.format(*r))


def group(recs: list[dict[str, Any]], key: Any) -> list[list[Any]]:
    g: dict[Any, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for r in recs:
        row = g[key(r)]
        row[0] += 1
        row[1] += n(r.get("prompt_tokens"))
        row[2] += n(r.get("completion_tokens"))
        row[3] += n(r.get("reasoning_tokens"))
        row[4] += n(r.get("total_tokens"))
        row[5] += r.get("status") != 200
    rows = [[k, *v] for k, v in g.items()]
    rows.sort(key=lambda x: -x[5])  # by total tokens
    return rows


def main(path: str) -> None:
    recs = load(path)
    if not recs:
        print("no llm_usage records found")
        return
    total = sum(n(r.get("total_tokens")) for r in recs)
    turns = {r["request_id"] for r in recs}
    print(f"{len(recs)} Groq calls, {len(turns)} requests, {total:,} tokens")

    hdr = ["", "calls", "prompt", "completion", "reasoning", "total", "failed"]
    table("By route", hdr, group(recs, lambda r: r["route"]))
    table("By caller and model", hdr, group(recs, lambda r: f"{r['caller']}  [{r['model']}]"))

    per_req = group(recs, lambda r: (r["request_id"], r["route"]))
    rows = [[f"{k[0]} {k[1]}", *v] for k, *v in per_req[:12]]
    table("Heaviest requests (one agent turn = one request)", hdr, rows)

    # Input tokens apportioned to prompt parts by each call's char share.
    parts: dict[str, float] = defaultdict(float)
    for r in recs:
        chars = r.get("chars") or {}
        size = sum(chars.values())
        pt = n(r.get("prompt_tokens"))
        for kind, c in chars.items():
            if size and pt:
                parts[kind] += pt * c / size
    pt_total = sum(parts.values()) or 1
    rows = [
        [k, f"{round(v):,}", f"{100 * v / pt_total:.0f}%"]
        for k, v in sorted(parts.items(), key=lambda x: -x[1])
    ]
    table("Where the input tokens went", ["part", "tokens (est.)", "share"], rows)

    bad = [r for r in recs if r.get("status") != 200 or n(r.get("attempt")) > 0]
    if bad:
        rows = [
            [r["caller"], r["status"], r.get("attempt", 0), (r.get("error") or "")[:90]]
            for r in bad[:15]
        ]
        table("Failed or retried calls", ["caller", "status", "attempt", "error"], rows)

    remaining = [r.get("remaining_tokens") for r in recs if r.get("remaining_tokens")]
    if remaining:
        print(f"\nlowest x-ratelimit-remaining-tokens seen: {min(int(x) for x in remaining):,}")


if __name__ == "__main__":
    main(sys.argv[1])
