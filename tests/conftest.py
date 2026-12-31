import pytest
import asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from typing import AsyncGenerator
from httpx import AsyncClient

from config import DB_USER, DB_PASS, DB_HOST, DB_PORT, DB_TEST, DB_NAME
from infrastructure.database.database import metadata,  get_session
from main import app


if not DB_TEST or DB_TEST == DB_NAME or DB_TEST in {"postgres", "template0", "template1"}:
    raise RuntimeError("Set DB_TEST to a separate disposable PostgreSQL database")

DATABASE_URL_TEST = f'postgresql+asyncpg://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_TEST}'
engine_test = create_async_engine(DATABASE_URL_TEST, poolclass=NullPool)
async_session_maker_test = sessionmaker(engine_test, class_=AsyncSession, expire_on_commit=False)
metadata.bind = engine_test

async def override_get_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_maker_test() as session:
        yield session

app.dependency_overrides[get_session] = override_get_session


@pytest.fixture(autouse=True, scope='session')
async def prepare_database():
    async with engine_test.begin() as conn:
        # A misconfigured test run must never drop existing application tables.
        await conn.run_sync(lambda sync: metadata.create_all(sync, checkfirst=False))
    yield
    async with engine_test.begin() as conn:
        await conn.run_sync(metadata.drop_all)


@pytest.fixture(autouse=True)
def isolate_email(monkeypatch):
    from unittest.mock import MagicMock
    monkeypatch.setattr("infrastructure.celery.worker.smtplib.SMTP", MagicMock())

@pytest.fixture(scope='session')
def event_loop(request):
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()

@pytest.fixture(scope="session")
async def ac() -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac


