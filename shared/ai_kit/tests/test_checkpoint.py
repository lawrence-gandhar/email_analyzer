import asyncio
import os

import pytest
from ai_kit.graph.checkpoint import open_checkpointer, plain_url, setup_checkpointer
from langgraph.checkpoint.base import empty_checkpoint

URL = os.getenv("TEST_PGVECTOR_URL")


def test_plain_url_drops_the_driver_name():
    assert plain_url("postgresql+psycopg://u:p@h:5432/db") == "postgresql://u:p@h:5432/db"
    assert plain_url("postgresql://u:p@h/db") == "postgresql://u:p@h/db"


@pytest.mark.skipif(not URL, reason="no test pgvector server")
def test_setup_is_repeatable_and_a_checkpoint_round_trips():
    config = {"configurable": {"thread_id": "t-checkpoint", "checkpoint_ns": ""}}

    async def scenario():
        await setup_checkpointer(URL)
        await setup_checkpointer(URL)
        checkpoint = empty_checkpoint()
        async with open_checkpointer(URL) as saver:
            await saver.aput(config, checkpoint, {"source": "input", "step": 0, "parents": {}}, {})
        async with open_checkpointer(URL) as other:  # a second job has its own connection
            return await other.aget_tuple(config), checkpoint["id"]

    found, checkpoint_id = asyncio.run(scenario())
    assert found is not None and found.checkpoint["id"] == checkpoint_id
