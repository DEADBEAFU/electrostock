"""REST API endpoints for electronic components."""

import sqlite3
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

from app.schemas import ComponentInput, ComponentResponse
from app.security import require_api_key
from app.services import components as service

router = APIRouter(
    prefix="/components",
    tags=["Components"],
    dependencies=[Depends(require_api_key)],
    responses={
        401: {"description": "Missing or invalid API key"},
    },
)

ComponentId = Annotated[int, Path(gt=0, le=9223372036854775807)]


@router.get(
    "",
    summary="Отримання списку електронних компонентів",
)
def list_components(
    request: Request,
    search: Annotated[str | None, Query(max_length=120)] = None,
    category: Annotated[str | None, Query(max_length=80)] = None,
    low_stock: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
) -> list[ComponentResponse]:
    return service.list_components(
        db_path=request.app.state.db_path,
        search=search.strip() if search is not None else None,
        category=category.strip() if category is not None else None,
        low_stock=low_stock,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{component_id}",
    summary="Отримання електронного компонента за ID",
    responses={404: {"description": "Component not found"}},
)
def get_component(
    request: Request,
    component_id: ComponentId,
) -> ComponentResponse:
    component = service.get_component(
        request.app.state.db_path,
        component_id,
    )

    if component is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Component not found",
        )

    return component


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Створення електронного компонента",
)
def create_component(
    request: Request,
    component: ComponentInput,
) -> ComponentResponse:
    return service.create_component(
        request.app.state.db_path,
        component,
    )


@router.put(
    "/{component_id}",
    summary="Оновлення електронного компонента",
    responses={404: {"description": "Component not found"}},
)
def update_component(
    request: Request,
    component_id: ComponentId,
    component: ComponentInput,
) -> ComponentResponse:
    updated = service.update_component(
        request.app.state.db_path,
        component_id,
        component,
    )

    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Component not found",
        )

    return updated


@router.delete(
    "/{component_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Видалення електронного компонента",
    responses={
        404: {"description": "Component not found"},
        409: {"description": "Component is used in a project BOM"},
    },
)
def delete_component(
    request: Request,
    component_id: ComponentId,
) -> Response:
    try:
        deleted = service.delete_component(
            request.app.state.db_path,
            component_id,
        )
    except sqlite3.IntegrityError as exc:
        if (
            exc.sqlite_errorcode in (
                sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY,
                sqlite3.SQLITE_CONSTRAINT_TRIGGER,
            )
            and str(exc) == "FOREIGN KEY constraint failed"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Component is used in a project BOM",
            ) from exc

        raise

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Component not found",
        )

    return Response(status_code=status.HTTP_204_NO_CONTENT)
