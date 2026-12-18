
"""Manage authenticated Databricks SQL connections."""

import os
from pathlib import Path

from databricks import sql
from databricks.sql.client import Connection
from dotenv import load_dotenv
from functools import lru_cache
from databricks.sdk import WorkspaceClient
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

def get_connection() -> Connection:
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
