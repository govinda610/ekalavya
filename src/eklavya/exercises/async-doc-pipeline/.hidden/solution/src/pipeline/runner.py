import asyncio
from dataclasses import dataclass


class ModelError(Exception):
    """The provider answered with an error. Trying again may work."""


@dataclass
class Result:
    doc: str
    summary: str | None
    error: str = ""
    tries: int = 0


def backoff(n: int) -> float:
    """Seconds to wait after failed try number `n` (1, 2, 3 ...)."""
    return min(8.0, 0.5 * 2 ** (n - 1))


async def summarise_all(docs: list[str], call, *, limit: int = 4, attempts: int = 3,
                        timeout: float = 5.0, sleep=asyncio.sleep) -> list[Result]:
    """Summarise every document with `await call(doc)`, following the rules in the README."""
    places = asyncio.Semaphore(limit)

    async def one(doc: str) -> Result:
        error = ""
        for n in range(1, attempts + 1):
            try:
                async with places:
                    return Result(doc, await asyncio.wait_for(call(doc), timeout), tries=n)
            except asyncio.TimeoutError:
                error = "timed out"
            except ModelError as e:
                error = str(e)
            if n < attempts:
                await sleep(backoff(n))
        return Result(doc, None, error, attempts)

    return list(await asyncio.gather(*(one(doc) for doc in docs)))
