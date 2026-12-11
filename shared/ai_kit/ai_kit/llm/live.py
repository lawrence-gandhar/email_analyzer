from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from ai_kit.llm.base import ModelError, Reply
from ai_kit.llm.gateway import GatewayClient


@dataclass(frozen=True)
class GatewayConfig:
    """One reading of the gateway settings. The key stays out of repr so it cannot reach a log line."""

    url: str
    key: str = field(repr=False)
    model: str
    timeout: int
    keys_unreadable: bool = False


class LiveGatewayClient:
    """A gateway client that asks for its configuration on every call.

    The underlying client is rebuilt only when the configuration differs from the last one."""

    def __init__(self, provider: Callable[[], GatewayConfig],
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._provider, self._transport = provider, transport
        self._config: GatewayConfig | None = None
        self._client: GatewayClient | None = None

    def _current(self) -> GatewayClient:
        config = self._provider()
        if config.keys_unreadable:
            raise ModelError("model_keys_unreadable", "the stored key cannot be read: enter it again on Settings")
        if self._client is None or config != self._config:
            self._client = GatewayClient(config.url, config.key, config.model, config.timeout, self._transport)
            self._config = config
        return self._client

    async def generate(self, system: str, user: str, schema: type[Reply]) -> Reply:
        return await self._current().generate(system, user, schema)

    async def check(self) -> None:
        await self._current().check()
