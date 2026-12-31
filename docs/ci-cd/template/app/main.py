"""Minimal HTTP contract for the example. Replace home() with your application."""
import os

import asyncpg
from fastapi import FastAPI

app = FastAPI()


@app.get("/")
async def home():
    return {"message": "Version 1", "environment": os.getenv("SHIP_PREVIEW") or "main"}


@app.get("/healthz")
async def health():
    connection = await asyncpg.connect(
        host=os.environ["DB_HOST"], port=int(os.environ["DB_PORT"]),
        user=os.environ["DB_USER"], password=os.environ["DB_PASS"],
        database=os.environ["DB_NAME"], timeout=3, command_timeout=3,
    )
    try:
        # In a real project also check a required table, e.g. SELECT id FROM ... LIMIT 0.
        await connection.execute("SELECT 1")
    finally:
        await connection.close()
    return {"status": "ok", "revision": os.getenv("SHIP_REVISION", "local")}
