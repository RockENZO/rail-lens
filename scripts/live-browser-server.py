"""Playwright only. Hold a model request open until the browser cancels it."""

import asyncio

import uvicorn

from backend.workbench.api import app


class Waiting:
    name = "test-only-blocked-provider"

    async def select(self, brief):
        return await self.advise(brief)

    async def advise(self, context):
        await asyncio.sleep(60)
        raise TimeoutError


app.state.live.model = Waiting()
uvicorn.run(app, host="127.0.0.1", port=0)
