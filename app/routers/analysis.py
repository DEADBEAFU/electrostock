"""REST API endpoint for assembly feasibility and cost analysis."""

from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    status,
)

from app.analysis_schemas import AssemblyAnalysisResponse
from app.security import require_api_key
from app.services.analysis import analyze_project

router = APIRouter(
    prefix="/projects",
    tags=["Projects"],
    dependencies=[Depends(require_api_key)],
    responses={
        401: {"description": "Missing or invalid API key"},
    },
)

ProjectId = Annotated[
    int,
    Path(gt=0, le=9223372036854775807),
]


@router.get(
    "/{project_id}/analysis",
    summary="Аналіз комплектації та вартості виготовлення",
    description=(
        "Розраховує потребу в компонентах, дефіцит, "
        "максимальну кількість пристроїв, загальну "
        "вартість комплектації та вартість закупівлі. "
        "Використовує офіційні валютні курси НБУ. "
        "Не змінює складські залишки."
    ),
    responses={
        404: {"description": "Project not found"},
    },
)
def get_assembly_analysis(
    request: Request,
    project_id: ProjectId,
    quantity: Annotated[
        int,
        Query(
            ge=1,
            le=10000,
            description="Кількість запланованих пристроїв",
        ),
    ] = 1,
) -> AssemblyAnalysisResponse:
    result = analyze_project(
        request.app.state.db_path,
        project_id,
        quantity,
    )

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    return result
