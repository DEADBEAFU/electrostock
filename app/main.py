"""ElectroStock FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.config import load_settings
from app.database import initialize_database
from app.routers.analysis import router as analysis_router
from app.routers.components import router as components_router
from app.routers.projects import router as projects_router
from app.schemas import AuthorResponse, AuthResponse, HealthResponse
from app.security import load_api_keys
from app.service_controls import (
    AuditMiddleware,
    RequestLimiter,
    require_controlled_api_key,
)
from app.version import APP_VERSION, resolve_git_revision

settings = load_settings()

RATE_LIMIT_RESPONSES = {
    429: {
        "description": "API key rate limit exceeded",
        "headers": {
            "Retry-After": {
                "description": "Seconds until the next allowed request",
                "schema": {
                    "type": "integer",
                },
            },
        },
    },
}


class VersionResponse(BaseModel):
    version: str
    git_commit: str


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.api_keys = load_api_keys(settings.api_keys_file)
    initialize_database(settings.db_path)
    application.state.db_path = settings.db_path
    application.state.git_revision = resolve_git_revision()
    application.state.rate_limiter = RequestLimiter()
    yield


app = FastAPI(
    title="ElectroStock API",
    description=(
        "API системи обліку електронних компонентів "
        "та планування комплектації електронних пристроїв."
    ),
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-API-Key"],
    expose_headers=["Retry-After"],
)

app.add_middleware(AuditMiddleware)

app.include_router(
    components_router,
    dependencies=[Depends(require_controlled_api_key)],
    responses=RATE_LIMIT_RESPONSES,
)

app.include_router(
    projects_router,
    dependencies=[Depends(require_controlled_api_key)],
    responses=RATE_LIMIT_RESPONSES,
)

app.include_router(
    analysis_router,
    dependencies=[Depends(require_controlled_api_key)],
    responses=RATE_LIMIT_RESPONSES,
)


@app.get("/author", tags=["Service"], summary="Інформація про автора")
def get_author() -> AuthorResponse:
    return AuthorResponse(
        name="Свінарьов Євген-Микола Сергійович",
        group="КІСК-12",
    )


@app.get("/health", tags=["Service"], summary="Перевірка працездатності API")
def get_health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.get("/version", tags=["Service"], summary="Версія застосунку")
def get_version(request: Request) -> VersionResponse:
    return VersionResponse(
        version=APP_VERSION,
        git_commit=request.app.state.git_revision,
    )


@app.get(
    "/auth/check",
    tags=["Service"],
    summary="Перевірка API-ключа",
    responses={
        401: {"description": "Missing or invalid API key"},
        **RATE_LIMIT_RESPONSES,
    },
)
def check_authentication(
    key_id: Annotated[str, Depends(require_controlled_api_key)],
) -> AuthResponse:
    return AuthResponse(
        authenticated=True,
        key_id=key_id,
    )
