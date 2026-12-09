"""Creates the tables LangGraph saves batch progress in. Run after the migrations: python -m app.checkpoints"""

import asyncio
import os

from ai_kit.graph.checkpoint import setup_checkpointer


def main() -> None:
    asyncio.run(setup_checkpointer(os.environ["DATABASE_URL"]))


if __name__ == "__main__":
    main()
