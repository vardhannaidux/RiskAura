"""Exactly-once *scoring* guard: each txn_id is claimed once in Redis (SET NX with 24 h TTL)."""
from __future__ import annotations

import json
from typing import Any

TTL_SECONDS = 24 * 3600


class IdempotencyGuard:
    def __init__(self, redis, prefix: str = "idem", ttl: int = TTL_SECONDS):
        self.r = redis          # redis.asyncio.Redis (or fakeredis.aioredis)
        self.prefix = prefix
        self.ttl = ttl

    def _k(self, txn_id: str) -> str:
        return f"{self.prefix}:{txn_id}"

    async def claim(self, txn_id: str) -> bool:
        """True the first time a txn_id is seen in the TTL window, False for duplicates."""
        return bool(await self.r.set(self._k(txn_id), "1", nx=True, ex=self.ttl))

    async def release(self, txn_id: str) -> None:
        """Undo a claim when processing failed before anything was emitted, so a retry can succeed."""
        await self.r.delete(self._k(txn_id))

    async def save_result(self, txn_id: str, result: dict[str, Any]) -> None:
        await self.r.set(f"{self.prefix}:res:{txn_id}", json.dumps(result, default=str), ex=self.ttl)

    async def get_result(self, txn_id: str) -> dict[str, Any] | None:
        raw = await self.r.get(f"{self.prefix}:res:{txn_id}")
        return json.loads(raw) if raw else None
