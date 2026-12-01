"""requirements.lock must cover pyproject.toml's dependencies.

The Docker image installs only what the lock lists, so a dependency added
to pyproject.toml without regenerating the lock would be missing in prod.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def _name(requirement: str) -> str:
    name = re.split(r"[\[<>=!~; ]", requirement.strip(), maxsplit=1)[0]
    return re.sub(r"[-_.]+", "-", name).lower()


def test_lock_covers_every_dependency() -> None:
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text())["project"]
    locked = {}
    for line in (BACKEND / "requirements.lock").read_text().splitlines():
        if "==" in line and not line.startswith((" ", "#")):
            name, version = line.split("==", 1)
            locked[_name(name)] = version.split(";")[0].strip()

    missing = [d for d in project["dependencies"] if _name(d) not in locked]
    assert not missing, (
        f"not in requirements.lock: {missing}. Regenerate it (command in backend/Dockerfile)."
    )
    # The bound that the lock exists to hold.
    assert locked["sentry-sdk"].startswith("2.")
