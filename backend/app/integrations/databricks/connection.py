
"""Manage authenticated Databricks SQL connections."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from threading import local
from time import monotonic

from databricks import sql
from databricks.sdk import WorkspaceClient
from databricks.sql.client import Connection
from dotenv import load_dotenv

from app.core.config import get_settings

# Locate the backend root directory.
BASE_DIR = Path(__file__).resolve().parents[3]

# Load environment variables.
load_dotenv(BASE_DIR / ".env")

@lru_cache(maxsize=1)
def get_workspace_client(hostname: str) -> WorkspaceClient:

    settings = get_settings()

    host = hostname.rstrip("/")

    if not host.startswith("https://"):
        host = f"https://{host}"

    auth_type = os.getenv(
        "DATABRICKS_AUTH_TYPE", "cli"
    ).strip().lower()

    # Docker authentication
    if auth_type == "pat":

        token = os.getenv(
            "DATABRICKS_TOKEN", ""
        ).strip()

        if not token:
            raise ValueError(
                "Databricks access token is missing."
            )

        return WorkspaceClient(
            host=host,
            token=token,
            auth_type="pat",
        )

    # Existing Windows authentication
    return WorkspaceClient(
        host=host,
        profile=settings.LLM_DATABRICKS_PROFILE,
        auth_type="databricks-cli",
    )


_worker = local()
_SESSION_LIFETIME_SECONDS = 120


@contextmanager
def get_connection() -> Iterator[Connection]:
    """Reuse one read-only warehouse session per worker, never across threads."""
    # Both callers use the same service identity and create a fresh cursor per query.
    idle = getattr(_worker, "idle", None)
    _worker.idle = None
    if idle and idle[0].open and monotonic() < idle[1]:
        connection, expires = idle
    else:
        if idle and idle[0].open:
            idle[0].close()
        connection = _open_connection()
        expires = monotonic() + _SESSION_LIFETIME_SECONDS

    try:
        yield connection
    except BaseException:
        # Never return a failed session to the next request.
        connection.close()
        raise
    else:
        if _worker.idle is None and connection.open and monotonic() < expires:
            _worker.idle = (connection, expires)
        else:
            connection.close()


def _open_connection() -> Connection:
    """Create and return a Databricks SQL connection."""
    settings = get_settings()

    session_configuration = {
    "STATEMENT_TIMEOUT": str(
        settings.QUERY_TIMEOUT_SECONDS
    )
    }
    hostname = os.getenv(
        "DATABRICKS_SERVER_HOSTNAME", ""
    ).strip()

    http_path = os.getenv(
        "DATABRICKS_HTTP_PATH", ""
    ).strip()

    auth_type = os.getenv(
        "DATABRICKS_AUTH_TYPE", "oauth"
    ).strip().lower()

    if not hostname or not http_path:
        raise ValueError(
            "Databricks hostname and HTTP path are required."
        )

    if hostname.startswith(("https://", "http://")):
        raise ValueError(
            "Server hostname must not contain http:// or https://."
        )
    if auth_type == "cli":

        workspace = get_workspace_client(hostname)

        def credential_provider():
            return workspace.config.authenticate

        return sql.connect(
            server_hostname=hostname,
            http_path=http_path,
            credentials_provider=credential_provider,
            session_configuration=session_configuration,
        )
    # OAuth authentication
    if auth_type == "oauth":
        return sql.connect(
            server_hostname=hostname,
            http_path=http_path,
            auth_type="databricks-oauth",
            session_configuration=session_configuration
        )

    # Personal Access Token authentication
    if auth_type == "pat":

        token = os.getenv(
            "DATABRICKS_TOKEN", ""
        ).strip()

        if not token:
            raise ValueError(
                "Databricks access token is missing."
            )

        return sql.connect(
            server_hostname=hostname,
            http_path=http_path,
            access_token=token,
            session_configuration=session_configuration,

        )

    raise ValueError(
        "Unsupported authentication method. Use oauth or pat."
    )
