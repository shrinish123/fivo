"""Packages the server needs only on some request paths, which a missing
transitive dependency would break without failing anything at startup."""

from pathlib import Path

LOCK = Path(__file__).resolve().parent.parent / "requirements.lock"


def _pinned() -> set[str]:
    names = set()
    for line in LOCK.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "==" in line:
            names.add(line.split("==", 1)[0].split("[", 1)[0].lower())
    return names


def test_google_sign_in_transport_is_pinned() -> None:
    """Google sign-in verifies tokens through google-auth's requests
    transport; without `requests` in the image every sign-in is a 500."""
    assert {"google-auth", "requests"} <= _pinned()


def test_google_sign_in_transport_imports() -> None:
    from google.auth.transport import requests  # noqa: F401
