"""REST API endpoints for projects and bills of materials."""

from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    status,
)

from app.project_schemas import (
    BomInput,
    ProjectDetailResponse,
    ProjectInput,
    ProjectResponse,
)
from app.security import require_api_key
from app.services import projects as service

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
    "",
    summary="Отримання списку проєктів",
)
def list_projects(
    request: Request,
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
) -> list[ProjectResponse]:
    return service.list_projects(
        db_path=request.app.state.db_path,
        search=search.strip() if search is not None else None,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{project_id}",
    summary="Отримання проєкту та його специфікації",
    responses={404: {"description": "Project not found"}},
)
def get_project(
    request: Request,
    project_id: ProjectId,
) -> ProjectDetailResponse:
    project = service.get_project(
        request.app.state.db_path,
        project_id,
    )

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    return project


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Створення проєкту електронного пристрою",
)
def create_project(
    request: Request,
    project: ProjectInput,
) -> ProjectResponse:
    return service.create_project(
        request.app.state.db_path,
        project,
    )


@router.put(
    "/{project_id}",
    summary="Оновлення проєкту",
    responses={404: {"description": "Project not found"}},
)
def update_project(
    request: Request,
    project_id: ProjectId,
    project: ProjectInput,
) -> ProjectResponse:
    updated = service.update_project(
        request.app.state.db_path,
        project_id,
        project,
    )

    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    return updated


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Видалення проєкту та його специфікації",
    responses={404: {"description": "Project not found"}},
)
def delete_project(
    request: Request,
    project_id: ProjectId,
) -> Response:
    deleted = service.delete_project(
        request.app.state.db_path,
        project_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/{project_id}/bom",
    summary="Повна заміна специфікації компонентів проєкту",
    responses={
        404: {"description": "Project not found"},
        422: {"description": "Invalid BOM or unknown components"},
    },
)
def replace_bom(
    request: Request,
    project_id: ProjectId,
    bom: BomInput,
) -> ProjectDetailResponse:
    try:
        updated = service.replace_bom(
            request.app.state.db_path,
            project_id,
            bom,
        )
    except service.MissingComponentsError as exc:
        missing_ids = ", ".join(
            str(component_id)
            for component_id in exc.component_ids
        )

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unknown component IDs: {missing_ids}",
        ) from exc

    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    return updated
