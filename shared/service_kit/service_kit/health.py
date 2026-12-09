import asyncio
import logging

from litestar import Request, Response, get

TIMEOUT_SECONDS = 3.0
logger = logging.getLogger(__name__)


async def run_checks(checks: dict) -> dict[str, str]:
    async def run(name, check) -> tuple[str, str]:
        try:
            await asyncio.wait_for(check(), TIMEOUT_SECONDS)
        except Exception as error:
            logger.warning("Health check failed", extra={"context": {"check": name, "type": type(error).__name__}})
            return name, "failed"
        return name, "ok"

    return dict(await asyncio.gather(*(run(name, check) for name, check in checks.items())))


@get("/health", skip_session=True)
async def health(request: Request) -> Response:
    results = await run_checks(request.app.state.health_checks)
    healthy = all(result == "ok" for result in results.values())
    return Response(
        {"status": "ok" if healthy else "failed", "checks": results}, status_code=200 if healthy else 503
    )
