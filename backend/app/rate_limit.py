"""Limitation de debit en memoire (fenetre glissante).

Suffisant pour un prototype mono-processus ; en production on utiliserait
Redis. Les endpoints couteux ou exposes retournent 429 avec Retry-After.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

_buckets: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def check_rate_limit(identity: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    """Retourne (autorise, retry_after_secondes)."""
    now = time.monotonic()
    with _lock:
        bucket = _buckets[identity]
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
            return False, retry_after
        bucket.append(now)
        return True, 0


def reset_rate_limits() -> None:
    """Utilise par les tests pour repartir d'un etat propre."""
    with _lock:
        _buckets.clear()
