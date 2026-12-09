from service_kit.repository import Repository

from app.filters.models import FilterRule


class FilterRepository(Repository):
    async def rules_for(self, mailbox_id: str) -> list[FilterRule]:
        return await self.find(FilterRule, FilterRule.mailbox_id == mailbox_id, order=FilterRule.created_at)

    async def enabled_rules(self, mailbox_id: str) -> list[FilterRule]:
        return await self.find(FilterRule, FilterRule.mailbox_id == mailbox_id, FilterRule.is_enabled.is_(True),
                               order=FilterRule.created_at)

    async def in_mailbox(self, mailbox_id: str, rule_id: str) -> FilterRule | None:
        found = await self.find(FilterRule, FilterRule.uuid == rule_id, FilterRule.mailbox_id == mailbox_id)
        return found[0] if found else None
