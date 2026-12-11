"""Data access for the companion app."""

from datetime import datetime

from service_kit.repository import Repository
from sqlalchemy import update

from app.companion.models import CompanionDevice


class CompanionRepository(Repository):
    async def rotate(self, device_id: str, old_hash: str, new_hash: str, expires_at: datetime,
                     seen_at: datetime) -> bool:
        """Replace the refresh token only while the old one is still the current one."""
        async with self._sessions.begin() as session:
            result = await session.execute(update(CompanionDevice).where(
                CompanionDevice.uuid == device_id, CompanionDevice.refresh_hash == old_hash,
                CompanionDevice.revoked_at.is_(None)
            ).values(refresh_hash=new_hash, expires_at=expires_at, last_seen_at=seen_at))
        return result.rowcount > 0
