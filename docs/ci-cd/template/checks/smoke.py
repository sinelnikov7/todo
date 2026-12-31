import asyncio
import os

import httpx

from app.main import app


async def get(path):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(path)


def test_home():
    assert asyncio.run(get("/")).status_code == 200


def test_database_and_revision():
    response = asyncio.run(get("/healthz"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "revision": os.environ["SHIP_REVISION"]}
