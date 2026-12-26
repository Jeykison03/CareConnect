from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

# prepare_threshold=None keeps us compatible with connection poolers such as Supabase's.
engine = create_engine(
    get_settings().database_url,
    pool_pre_ping=True,
    pool_size=10,  # a page can send several requests at once; opening connections is slow
    max_overflow=5,
    connect_args={"prepare_threshold": None},
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Generator[Session]:
    with SessionLocal() as db:
        yield db
