
from secrets import compare_digest

from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader

from app.core.config import get_settings


api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
)


def get_current_user(
    api_key: str | None = Depends(api_key_header),
) -> str:

    settings = get_settings()

    configured_keys = {
        "user_a": settings.API_KEY_USER_A,
        "user_b": settings.API_KEY_USER_B,
    }

    if api_key is not None:

        for user_id, secret in configured_keys.items():

            if secret is None:
                continue

            expected_key = secret.get_secret_value()

            if len(expected_key) < 32:
                continue

            if compare_digest(
                api_key.encode("utf-8"),
                expected_key.encode("utf-8"),
            ):
                return user_id

    raise HTTPException(
        status_code=401,
        headers={
            "WWW-Authenticate": "APIKey"
        },
        detail={
            "code": "UNAUTHORIZED",
            "message": "Missing or invalid API key.",
        },
    )
