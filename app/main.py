"""ElectroStock FastAPI application."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import load_settings
from app.schemas import AuthorResponse, HealthResponse

settings = load_settings()

app = FastAPI(
    title="ElectroStock API",
    description=(
        "API системи обліку електронних компонентів "
        "та планування комплектації електронних пристроїв."
    ),
    version="0.1.0.dev0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-API-Key"],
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
