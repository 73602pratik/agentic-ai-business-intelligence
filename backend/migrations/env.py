
from logging.config import fileConfig

from alembic import context

from app.database.connection import get_engine
from app.database.models import Base


# ======================================
# ALEMBIC CONFIGURATION
# ======================================

config = context.config

if config.config_file_name is not None:
    fileConfig(
        config.config_file_name,
        disable_existing_loggers=False,
    )


# ======================================
# SQLALCHEMY MODEL METADATA
# ======================================

target_metadata = Base.metadata


# ======================================
# OFFLINE MIGRATIONS
# ======================================

def run_migrations_offline() -> None:

    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={
            "paramstyle": "named"
        },
        compare_type=True,
    )

    with context.begin_transaction():

        context.run_migrations()


# ======================================
# ONLINE MIGRATIONS
# ======================================

def run_migrations_online() -> None:

    engine = get_engine()

    try:

        with engine.connect() as connection:

            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                compare_server_default=True,
            )

            with context.begin_transaction():

                context.run_migrations()

    finally:

        engine.dispose()


# ======================================
# MIGRATION EXECUTION
# ======================================

if context.is_offline_mode():

    run_migrations_offline()

else:

    run_migrations_online()
