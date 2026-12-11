"""Data access for the client list."""

from service_kit.repository import Repository
from sqlalchemy import delete

from app.clients.models import Client, ClientEmail, IgnoreRule


class ClientRepository(Repository):
    async def owned(self, owner: str) -> list[Client]:
        return await self.find(Client, Client.owner_username == owner, order=Client.name)

    async def emails(self, owner: str) -> dict[str, list[str]]:
        """Each client's addresses, by client."""
        found: dict[str, list[str]] = {}
        for row in await self.find(ClientEmail, ClientEmail.owner_username == owner, order=ClientEmail.id):
            found.setdefault(row.client_id, []).append(row.address)
        return found

    async def ignored(self, owner: str) -> list[IgnoreRule]:
        return await self.find(IgnoreRule, IgnoreRule.owner_username == owner, order=IgnoreRule.id)

    async def save(self, client: Client, addresses: list[str]) -> None:
        """The client and its addresses together."""
        async with self._sessions.begin() as session:
            await session.merge(client)
            await session.flush()
            await session.execute(delete(ClientEmail).where(ClientEmail.client_id == client.uuid))
            session.add_all([ClientEmail(client_id=client.uuid, owner_username=client.owner_username, address=a)
                             for a in addresses])
