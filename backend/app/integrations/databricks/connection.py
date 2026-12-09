
"""Manage authenticated Databricks SQL connections."""

import os
from pathlib import Path

from databricks import sql
from databricks.sql.client import Connection
from dotenv import load_dotenv


# Locate the backend root directory.
BASE_DIR = Path(__file__).resolve().parents[3]

# Load environment variables.
load_dotenv(BASE_DIR / ".env")


def get_connection() -> Connection:
    """Create and return a Databricks SQL connection."""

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

    # OAuth authentication
    if auth_type == "oauth":
        return sql.connect(
            server_hostname=hostname,
            http_path=http_path,
            auth_type="databricks-oauth",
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
        )

    raise ValueError(
        "Unsupported authentication method. Use oauth or pat."
    )
