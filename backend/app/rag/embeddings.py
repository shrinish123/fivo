"""Pluggable embedding backend.

- Default: deterministic stub hashing each token into a 384-d float vector.
  Always available, no extra deps. Useless for semantic search but keeps the
  pipeline runnable in dev/tests without pulling 100MB+ of model weights.
- Real: sentence-transformers if installed (`pip install sentence-transformers`).
  Set FIVO_EMBED_BACKEND=sentence-transformers in the env to opt in.

Both backends produce 384-dim vectors (matching MiniLM-L6 family).
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import re
import threading
from typing import TYPE_CHECKING

from app.models.embedding import EMBEDDING_DIM

if TYPE_CHECKING:
    from typing import Protocol

    class _Backend(Protocol):
        name: str

        def embed(self, text: str) -> list[float]: ...


logger = logging.getLogger(__name__)

_lock = threading.Lock()
_backend: object | None = None


class StubBackend:
    """Hash-based deterministic embeddings. Distance between vectors is
    keyword-overlap-shaped, so it's good enough for unit tests but lacks real
    semantic awareness."""

    name = "stub-hash-v1"

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * EMBEDDING_DIM
        tokens = re.findall(r"[A-Za-z0-9]+", text.lower()) or [text.lower()]
        for tok in tokens:
            h = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % EMBEDDING_DIM
            sign = -1.0 if (h[4] & 1) else 1.0
            vec[idx] += sign
        # L2-normalize so the <-> cosine distance behaves predictably.
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


class SentenceTransformersBackend:
    name = "sentence-transformers/all-MiniLM-L6-v2"

    def __init__(self) -> None:
        # Imported lazily: sentence-transformers pulls in torch, which costs
        # seconds of import time and is only needed when this backend is
        # actually selected.
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    def embed(self, text: str) -> list[float]:
        vec = self._model.encode(text, normalize_embeddings=True)
        return [float(x) for x in vec]


def _resolve_backend() -> object:
    requested = os.environ.get("FIVO_EMBED_BACKEND", "stub").lower()
    if requested in ("sentence-transformers", "st"):
        try:
            return SentenceTransformersBackend()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "sentence-transformers requested but unavailable (%s); falling back to stub",
                exc,
            )
    return StubBackend()


def backend() -> object:
    global _backend
    if _backend is None:
        with _lock:
            if _backend is None:
                _backend = _resolve_backend()
    return _backend


def embed(text: str) -> list[float]:
    return backend().embed(text)  # type: ignore[attr-defined]


def model_name() -> str:
    return backend().name  # type: ignore[attr-defined]


# Test helper — wipe cached backend so monkeypatches stick across tests.
def reset_for_tests() -> None:
    global _backend
    with _lock:
        _backend = None
