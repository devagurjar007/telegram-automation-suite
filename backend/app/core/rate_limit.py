"""Sliding-window rate limiter supporting Redis with safe in-memory fallback for tests/dev."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any


class RateLimiter:
    def __init__(self) -> None:
        self._memory_buckets: dict[str, deque[float]] = defaultdict(deque)

    async def check(
        self,
        key: str,
        limit: int,
        window_seconds: int,
        redis_client: Any = None,
    ) -> tuple[bool, int]:
        """Returns (allowed, retry_after_seconds)."""
        now = time.time()
        if redis_client is not None:
            try:
                redis_key = f"rl:{key}"
                pipe = redis_client.pipeline()
                pipe.zremrangebyscore(redis_key, 0, now - window_seconds)
                pipe.zcard(redis_key)
                pipe.zadd(redis_key, {f"{now}:{id(pipe)}": now})
                pipe.expire(redis_key, window_seconds)
                results = await pipe.execute()
                current_count = int(results[1])
                if current_count >= limit:
                    return False, max(1, window_seconds)
                return True, 0
            except Exception:
                # Fall back to memory limiter if Redis is temporarily unavailable
                pass

        bucket = self._memory_buckets[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(window_seconds - (now - bucket[0])))
            return False, retry_after
        bucket.append(now)
        return True, 0

    def reset(self) -> None:
        self._memory_buckets.clear()
