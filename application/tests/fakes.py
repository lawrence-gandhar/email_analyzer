"""Stand-ins for the network: a mail provider that records its use, and a name resolver."""

from app.mail_providers.base import Connection, ProviderError

PUBLIC = "93.184.216.34"


class FakeProviders:
    """A `provider_factory` whose providers succeed unless `fail` is set; every connection is recorded."""

    def __init__(self) -> None:
        self.fail: str | None = None
        self.tested: list[Connection] = []
        self.kinds: list[str] = []

    def __call__(self, kind: str, connection: Connection):
        self.kinds.append(kind)
        outer = self

        class Provider:
            def test_connection(self) -> None:
                outer.tested.append(connection)
                if outer.fail:
                    raise ProviderError(outer.fail)

            def fetch(self, since_uid, limit):
                return []

            def fetch_sent(self, since_uid, limit):
                return []

        return Provider()


def resolver(*addresses: str):
    """A resolver that answers with these addresses for any host (none means the name is unknown)."""

    async def resolve(host: str, port: int) -> list[str]:
        return list(addresses)

    return resolve
