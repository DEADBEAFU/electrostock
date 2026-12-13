"""Application configuration."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True, slots=True)
class Settings:
    db_path: Path
    api_keys_file: Path
    allowed_origins: tuple[str, ...]


def load_settings() -> Settings:
    file_values = dotenv_values(
        PROJECT_ROOT / ".env",
        interpolate=False,
    )

    def get_required(name: str) -> str:
        value = os.environ.get(name, file_values.get(name))

        if value is None or not value.strip():
            raise RuntimeError(f"Missing configuration variable: {name}")

        return value.strip()

    db_path = get_required("ELECTROSTOCK_DB_PATH")
    api_keys_file = get_required("ELECTROSTOCK_API_KEYS_FILE")
    origins_value = get_required("ELECTROSTOCK_ALLOWED_ORIGINS")

    allowed_origins = tuple(
        origin.strip() for origin in origins_value.split(",")
        if origin.strip()
    )

    if not allowed_origins:
        raise RuntimeError("At least one CORS origin is required")

    for origin in allowed_origins:
        parsed = urlsplit(origin)

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or "*" in origin
        ):
            raise RuntimeError(f"Invalid CORS origin: {origin}")

    return Settings(
        db_path=(PROJECT_ROOT / db_path).resolve(),
        api_keys_file=(PROJECT_ROOT / api_keys_file).resolve(),
        allowed_origins=allowed_origins,
    )
