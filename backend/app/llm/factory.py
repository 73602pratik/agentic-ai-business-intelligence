
"""LLM factory using Databricks Unity Gateway."""

import logging
import os
from functools import lru_cache

from app.integrations.databricks.connection import (get_workspace_client)
from langchain_openai import ChatOpenAI
from langchain_core.language_models import BaseChatModel

from app.core.config import get_settings


logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_llm() -> BaseChatModel:
    """Initialize the Databricks-hosted LLM."""

    settings = get_settings()

    if settings.LLM_PROVIDER != "databricks":
        raise ValueError("Unsupported LLM provider.")

    # Retrieve model identifier
    endpoint = settings.LLM_DATABRICKS_ENDPOINT.strip()

    if not endpoint:
        raise ValueError(
            "LLM_DATABRICKS_ENDPOINT is missing."
        )

    # Prepare workspace URL
    host = settings.DATABRICKS_SERVER_HOSTNAME.strip()

    if not host:
        raise ValueError("Databricks hostname is missing.")

    if not host.startswith("https://"):
        host = f"https://{host}"

    host = host.rstrip("/")

    # Configure authentication
    if settings.LLM_DATABRICKS_AUTH == "cli":

        hostname = os.getenv("DATABRICKS_SERVER_HOSTNAME", "").strip()
        if not hostname:
            raise ValueError("Databricks server hostname is not configured.")

        workspace = get_workspace_client(hostname)

        def get_token() -> str:
            headers = workspace.config.authenticate()

            authorization = headers.get(
                "Authorization", ""
            )

            if not authorization.startswith("Bearer "):
                raise RuntimeError(
                    "Databricks authentication failed."
                )

            return authorization.removeprefix("Bearer ")

        api_key = get_token

    else:

        if settings.DATABRICKS_TOKEN is None:
            raise ValueError("Databricks token is missing.")

        api_key = (
            settings.DATABRICKS_TOKEN.get_secret_value()
        )

    # Initialize Unity Gateway chat model
    model = ChatOpenAI(
        model=endpoint,
        base_url=f"{host}/ai-gateway/mlflow/v1",
        api_key=api_key,
        temperature=settings.LLM_TEMPERATURE,
        timeout=settings.LLM_TIMEOUT,
        max_retries=settings.LLM_MAX_RETRIES,
        use_responses_api=False,
        extra_body={
            "max_tokens": settings.LLM_MAX_TOKENS,
            "reasoning_effort": "low",
        },
    )

    logger.info(
        "Unity Gateway LLM initialized: %s",
        endpoint,
    )

    return model
