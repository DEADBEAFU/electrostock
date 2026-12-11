"""API key loading, verification and FastAPI authentication."""

import hashlib
import hmac
import json
import re
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

api_key_header = APIKeyHeader(
    name="X-API-Key",
    scheme_name="ElectroStockApiKey",
    description="API-ключ для доступу до захищених маршрутів ElectroStock.",
    auto_error=False,
)


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def load_api_keys(file_path: Path) -> dict[str, str]:
    try:
        records = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RuntimeError("Unable to load API key configuration") from None

    if not isinstance(records, dict) or not records:
        raise RuntimeError("API key configuration must be a non-empty object")

    api_keys: dict[str, str] = {}

    for key_id, digest in records.items():
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key_id):
            raise RuntimeError("Invalid API key identifier")

        if not isinstance(digest, str) or not re.fullmatch(
            r"[0-9a-f]{64}", digest
        ):
            raise RuntimeError("Invalid API key hash")

        if digest in api_keys.values():
            raise RuntimeError("Duplicate API key hash")

        api_keys[key_id] = digest

    return api_keys


def authenticate_api_key(
    api_key: str | None,
    api_keys: dict[str, str],
) -> str | None:
    if not api_key or len(api_key) > 256 or not api_key.isascii():
        return None

    supplied_hash = hash_api_key(api_key)
    authenticated_id = None

    for key_id, stored_hash in api_keys.items():
        if hmac.compare_digest(supplied_hash, stored_hash):
            authenticated_id = key_id

    return authenticated_id


def require_api_key(
    request: Request,
    api_key: Annotated[str | None, Security(api_key_header)],
) -> str:
    key_id = authenticate_api_key(
        api_key,
        request.app.state.api_keys,
    )

    if key_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key",
            headers={"WWW-Authenticate": "APIKey"},
        )

    return key_id
