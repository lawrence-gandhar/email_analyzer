import logging

import httpx
from pydantic import ValidationError

from ai_kit.llm.base import ModelError, Reply
from ai_kit.llm.replies import correction, parse, problems
from ai_kit.llm.usage import record
from ai_kit.settings import AISettings

logger = logging.getLogger(__name__)
_FAILURES = {401: "model_unauthorized", 403: "model_unauthorized", 404: "model_missing",
             429: "model_rate_limited", 502: "model_unavailable", 503: "model_unavailable",
             504: "model_unavailable"}
_ADVICE = {"model_unauthorized": ": check the key on Settings",
           "model_missing": ": check the address and model on Settings"}


def _require_everything(node):
    """The same JSON schema with every property required, so the model cannot skip one."""
    if isinstance(node, list):
        return [_require_everything(item) for item in node]
    if not isinstance(node, dict):
        return node
    strict = {key: _require_everything(value) for key, value in node.items() if key != "default"}
    if "properties" in strict:
        strict["required"] = list(strict["properties"])
    return strict


class GatewayClient:
    """Structured generation and status from one OpenAI-compatible gateway."""

    def __init__(self, url: str, key: str, model: str, timeout: int,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._url, self._key, self.model = url.strip(), key, model
        self._timeout, self._transport = timeout, transport

    async def _call(self, body: dict, timeout: int | None = None) -> dict:
        if not self._url or not self._key:
            raise ModelError("model_not_configured", "the gateway address or key is missing on Settings")
        try:
            async with httpx.AsyncClient(transport=self._transport,
                                         headers={"Authorization": f"Bearer {self._key}"},
                                         timeout=httpx.Timeout(timeout or self._timeout, connect=10)) as client:
                response = await client.post(self._url, json=body)
        except httpx.TimeoutException:
            raise ModelError("model_timeout", f"no answer after {timeout or self._timeout} seconds") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ModelError("model_unreachable", "the model server could not be reached") from None
        if response.status_code >= 400:
            # The status only: replies can repeat the prompt, which holds email text.
            logger.warning("Model server error", extra={"context": {"status": response.status_code}})
            code = _FAILURES.get(response.status_code, "model_error")
            raise ModelError(code, f"the model server answered HTTP {response.status_code}{_ADVICE.get(code, '')}")
        try:
            return response.json()
        except ValueError:
            raise ModelError("model_bad_reply", "the model server's answer was not JSON") from None

    async def generate(self, system: str, user: str, schema: type[Reply]) -> Reply:
        """Ask for `schema`. A reply that cannot be used is asked for once more, told what was wrong and given
        the exact shape, because some gateways do not enforce `response_format`. Its own words are not sent back."""
        strict = _require_everything(schema.model_json_schema())
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        for attempt in (1, 2):
            try:
                data = await self._call({
                    "model": self.model, "temperature": 0,
                    "response_format": {"type": "json_schema", "json_schema": {
                        "name": schema.__name__, "strict": True, "schema": strict}},
                    "messages": messages,
                })
            except ModelError as error:
                if error.code == "model_timeout":
                    record(None)  # it may have run and been charged: its tokens are unknown
                raise
            record(data)
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                content = ""
            try:
                return parse(schema, content)
            except ValidationError as error:
                if attempt == 2:
                    raise ModelError("model_bad_reply",
                                     f"the reply did not match the expected shape ({problems(error)})") from None
                messages = [*messages, {"role": "user", "content": correction(error, strict)}]
        raise ModelError("model_bad_reply")  # unreachable: the loop returns or raises

    async def check(self) -> None:
        """One tiny request to the configured endpoint: it proves the address, key and model together."""
        await self._call({"model": self.model, "temperature": 0, "max_tokens": 1,
                          "messages": [{"role": "user", "content": "ok"}]})


def gateway_client(settings: AISettings) -> GatewayClient:
    return GatewayClient(settings.llm_url, settings.llm_key.get_secret_value(), settings.llm_model,
                         settings.llm_timeout)
