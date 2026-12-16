import asyncio
from uuid import uuid7

from app.infrastructure.redis_rate_limiter import open_redis_rate_limiter
from app.modules.identity.ports import RateLimiter


async def test_counts_hits_in_a_window_that_expires(redis_url: str) -> None:
    key = f"test:{uuid7()}"
    async with open_redis_rate_limiter(redis_url) as redis_limiter:
        limiter: RateLimiter = redis_limiter
        assert await limiter.count(key) == 0
        assert await limiter.hit(key, 1) == 1
        assert await limiter.hit(key, 60) == 2
        assert await limiter.count(key) == 2

        # The window is fixed by the first hit: later hits do not extend it.
        await asyncio.sleep(1.1)
        assert await limiter.count(key) == 0
        assert await limiter.hit(key, 60) == 1


async def test_reset_clears_the_count(redis_url: str) -> None:
    key = f"test:{uuid7()}"
    async with open_redis_rate_limiter(redis_url) as limiter:
        await limiter.hit(key, 60)
        await limiter.reset(key)
        assert await limiter.count(key) == 0
