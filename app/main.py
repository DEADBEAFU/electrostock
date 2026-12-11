from fastapi import FastAPI

app = FastAPI(
    title="ElectroStock API",
    description=(
        "API системи обліку електронних компонентів "
        "та планування комплектації електронних пристроїв."
    ),
    version="0.1.0.dev0",
)


@app.get("/author", tags=["Service"], summary="Інформація про автора")
def get_author() -> dict[str, str]:
    return {
        "name": "Свінарьов Євген-Микола Сергійович",
        "group": "КІСК-12",
    }


@app.get("/health", tags=["Service"], summary="Перевірка працездатності API")
def get_health() -> dict[str, str]:
    return {"status": "ok"}
