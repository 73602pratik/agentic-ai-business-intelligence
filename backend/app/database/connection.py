
import logging

from functools import lru_cache

from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine

from app.core.config import get_settings


logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_engine() -> Engine:

    settings = get_settings()

    if (
        settings.POSTGRES_PASSWORD is None
        or not settings.POSTGRES_PASSWORD.get_secret_value()
    ):
        raise ValueError(
            "PostgreSQL password is not configured."
        )

    database_url = URL.create(
        drivername="postgresql+psycopg",
        username=settings.POSTGRES_USER,
        password=(
            settings.POSTGRES_PASSWORD
            .get_secret_value()
        ),
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
        database=settings.POSTGRES_DB,
    )

    engine = create_engine(
        database_url,
        pool_size=settings.POSTGRES_POOL_SIZE,
        max_overflow=settings.POSTGRES_MAX_OVERFLOW,
        pool_timeout=settings.POSTGRES_POOL_TIMEOUT,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout":
                settings.POSTGRES_CONNECT_TIMEOUT,
        },
        echo=False,
        hide_parameters=True,
    )

    logger.info(
        "PostgreSQL engine initialized"
    )

    return engine
