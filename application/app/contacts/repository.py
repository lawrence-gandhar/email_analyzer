"""Rows of what was said about contacts."""

from service_kit.repository import Repository

from app.contacts.models import Contact


class ContactRepository(Repository):
    async def of(self, clients: list[str]) -> list[Contact]:
        return await self.find(Contact, Contact.client.in_(clients)) if clients else []
