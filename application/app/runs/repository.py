from service_kit.repository import Repository

from app.runs.models import PipelineRun


class RunRepository(Repository):
    async def stored(self, run_id: str) -> PipelineRun | None:
        return await self.get(PipelineRun, run_id)
