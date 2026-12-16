from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.asyncio import Redis

KEY_PREFIX = "rate-limit:"


class RedisRateLimiter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def hit(self, key: str, window_seconds: int) -> int:
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(KEY_PREFIX + key)
            pipe.expire(KEY_PREFIX + key, window_seconds, nx=True)
            count, _ = await pipe.execute()
        return int(count)

    async def count(self, key: str) -> int:
        value = await self._redis.get(KEY_PREFIX + key)
        return int(value) if value is not None else 0

    async def reset(self, key: str) -> None:
        await self._redis.delete(KEY_PREFIX + key)


@asynccontextmanager
async def open_redis_rate_limiter(redis_url: str) -> AsyncIterator[RedisRateLimiter]:
    redis = Redis.from_url(redis_url)
    try:
        yield RedisRateLimiter(redis)
    finally:
        await redis.aclose()
