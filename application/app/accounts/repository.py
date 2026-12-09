from service_kit.repository import Repository

from app.accounts.models import Staff


class StaffRepository(Repository):
    async def get_staff(self, staff_id: str) -> Staff | None:
        return await self.get(Staff, staff_id)

    async def by_username(self, username: str) -> Staff | None:
        found = await self.find(Staff, Staff.username == username)
        return found[0] if found else None

    async def active_by_stamp(self, stamp: str) -> Staff | None:
        found = await self.find(Staff, Staff.session_stamp == stamp, Staff.is_active.is_(True))
        return found[0] if found else None

    async def all_staff(self) -> list[Staff]:
        return await self.find(Staff, order=Staff.username)
