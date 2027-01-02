from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from starlette.requests import HTTPConnection

from app.config import get_settings

settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    hide_parameters=True,   # The text of an error reaches the logs: without the data of anybody
    # What one process with one processor can use. Each connection is some MB of PostgreSQL, and prepares every question again. One over the size
    # is closed as soon as it is given back and opened again for the next burst, so there are none: whoever comes meanwhile waits for their turn
    pool_size=12,
    max_overflow=0,
    pool_recycle=1800,      # Recycle connections every 30 minutes
    pool_pre_ping=True,     # Verify connections before use
    pool_timeout=30,        # Wait up to 30s for available connection
)

async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


async def get_db(connection: HTTPConnection):
    """The session of a request. What is told after the answer, as to the bot, uses it too, so it is closed at the end of everything. That is
    late to save: saved_before_the_answer does it, and here what those tasks changed."""
    async with async_session() as session:
        connection.state.db = session
        try:
            yield session
            await session.commit()
        except Exception:  # Intentionally broad: rollback any DB error then re-raise
            await session.rollback()
            raise
        finally:
            await session.close()


async def saved_before_the_answer(connection: HTTPConnection):
    """In every route (main.py), with the scope of the function: it ends before the answer goes out. Without it, somebody hears that it is done
    before it is saved, and also when it could not be saved."""
    yield
    if session := getattr(connection.state, "db", None):
        await session.commit()


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
