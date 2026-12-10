"""Records a contact's role and influence. The caller has checked that this person's mail holds the contact."""

from sqlalchemy.exc import IntegrityError

from app.contacts.models import Contact
from app.contacts.repository import ContactRepository


class ContactService:
    def __init__(self, repository: ContactRepository) -> None:
        self._repository = repository

    async def of(self, clients: list[str]) -> dict[tuple[str, str], Contact]:
        return {(row.client, row.address): row for row in await self._repository.of(clients)}

    async def set(self, client: str, address: str, username: str, **values: str) -> None:
        """`values` are role, influence or both."""
        row = (await self.of([client])).get((client, address))
        if row is None:
            try:
                await self._repository.add(Contact(client=client, address=address, set_by=username, **values))
                return
            except IntegrityError:  # somebody else added it first
                row = (await self.of([client]))[client, address]
        await self._repository.change(Contact, row.uuid, set_by=username, **values)
