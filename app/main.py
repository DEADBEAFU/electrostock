"""ElectroStock FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import load_settings
from app.database import initialize_database
from app.routers.analysis import router as analysis_router
from app.routers.components import router as components_router
from app.routers.projects import router as projects_router
from app.schemas import AuthorResponse, AuthResponse, HealthResponse
from app.security import load_api_keys, require_api_key

settings = load_settings()


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.api_keys = load_api_keys(settings.api_keys_file)
    initialize_database(settings.db_path)
    application.state.db_path = settings.db_path
    yield


app = FastAPI(
    title="ElectroStock API",
    description=(
        "API системи обліку електронних компонентів "
        "та планування комплектації електронних пристроїв."
    ),
    version="1.0.0.dev0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-API-Key"],
)

app.include_router(components_router)
app.include_router(projects_router)
app.include_router(analysis_router)


@app.get("/author", tags=["Service"], summary="Інформація про автора")
def get_author() -> AuthorResponse:
    return AuthorResponse(
        name="Свінарьов Євген-Микола Сергійович",
        group="КІСК-12",
    )


@app.get("/health", tags=["Service"], summary="Перевірка працездатності API")
def get_health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.get(
    "/auth/check",
    tags=["Service"],
    summary="Перевірка API-ключа",
    responses={401: {"description": "Missing or invalid API key"}},
)
def check_authentication(
    key_id: Annotated[str, Depends(require_api_key)],
) -> AuthResponse:
    return AuthResponse(
        authenticated=True,
        key_id=key_id,
    )
