from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy import MetaData
from sqlalchemy.orm import declarative_base

from config import DB_USER, DB_PASS, DB_HOST, DB_PORT, DB_NAME, PREVIEW

metadata = MetaData()
Base = declarative_base(metadata=metadata)
DATABASE_URL = f'postgresql+asyncpg://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}'
# Up to two previews and one replacement process share an eight-connection role.
pool_options = {"pool_size": 2, "max_overflow": 0} if PREVIEW else {}
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True, hide_parameters=True, **pool_options)
async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def get_session() -> AsyncSession:
    async with async_session() as session:
        yield session
