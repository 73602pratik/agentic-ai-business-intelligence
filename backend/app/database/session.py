
from functools import lru_cache

from sqlalchemy.orm import Session, sessionmaker

from app.database.connection import get_engine


# ======================================
# SESSION FACTORY
# ======================================

@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:

    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        expire_on_commit=False,
    )
