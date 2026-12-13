"""CRUD operations for projects and bill of materials management."""

import sqlite3
from pathlib import Path

from app.database import database_connection
from app.project_schemas import (
    BomInput,
    BomItemResponse,
    ProjectDetailResponse,
    ProjectInput,
    ProjectResponse,
)
from app.schemas import ComponentResponse


class MissingComponentsError(ValueError):
    def __init__(self, component_ids: list[int]) -> None:
        self.component_ids = component_ids
        super().__init__("One or more components do not exist")


def list_projects(
    db_path: Path,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[ProjectResponse]:
    query = "SELECT * FROM projects"
    parameters: list[str | int] = []

    if search:
        query += """
            WHERE instr(casefold(name), ?) > 0
               OR instr(casefold(description), ?) > 0
        """
        parameters.extend([search.casefold()] * 2)

    query += " ORDER BY id DESC LIMIT ? OFFSET ?"
    parameters.extend([limit, offset])

    with database_connection(db_path) as connection:
        connection.create_function(
            "casefold",
            1,
            str.casefold,
            deterministic=True,
        )
        rows = connection.execute(query, parameters).fetchall()

    return [
        ProjectResponse.model_validate(dict(row))
        for row in rows
    ]


def _read_project_detail(
    connection: sqlite3.Connection,
    project_id: int,
) -> ProjectDetailResponse | None:
    project = connection.execute(
        "SELECT * FROM projects WHERE id = ?",
        (project_id,),
    ).fetchone()

    if project is None:
        return None

    rows = connection.execute(
        """
        SELECT c.*, b.required_quantity
        FROM bom_items AS b
        JOIN components AS c ON c.id = b.component_id
        WHERE b.project_id = ?
        ORDER BY b.component_id
        """,
        (project_id,),
    ).fetchall()

    bom: list[BomItemResponse] = []

    for row in rows:
        data = dict(row)
        required_quantity = data.pop("required_quantity")
        component = ComponentResponse.model_validate(data)

        bom.append(
            BomItemResponse(
                component_id=component.id,
                required_quantity=required_quantity,
                component=component,
            )
        )

    return ProjectDetailResponse(
        **dict(project),
        bom=bom,
    )


def get_project(
    db_path: Path,
    project_id: int,
) -> ProjectDetailResponse | None:
    with database_connection(db_path) as connection:
        connection.execute("BEGIN")

        return _read_project_detail(
            connection,
            project_id,
        )


def create_project(
    db_path: Path,
    project: ProjectInput,
) -> ProjectResponse:
    query = """
        INSERT INTO projects (name, description)
        VALUES (:name, :description)
        RETURNING *
    """

    with database_connection(db_path) as connection:
        row = connection.execute(
            query,
            project.model_dump(),
        ).fetchone()

        return ProjectResponse.model_validate(dict(row))


def update_project(
    db_path: Path,
    project_id: int,
    project: ProjectInput,
) -> ProjectResponse | None:
    query = """
        UPDATE projects
        SET
            name = :name,
            description = :description,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = :id
        RETURNING *
    """

    parameters = project.model_dump()
    parameters["id"] = project_id

    with database_connection(db_path) as connection:
        row = connection.execute(query, parameters).fetchone()

        if row is None:
            return None

        return ProjectResponse.model_validate(dict(row))


def delete_project(
    db_path: Path,
    project_id: int,
) -> bool:
    with database_connection(db_path) as connection:
        cursor = connection.execute(
            "DELETE FROM projects WHERE id = ?",
            (project_id,),
        )

        return cursor.rowcount == 1


def replace_bom(
    db_path: Path,
    project_id: int,
    bom: BomInput,
) -> ProjectDetailResponse | None:
    with database_connection(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        project = connection.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

        if project is None:
            return None

        component_ids = [
            item.component_id
            for item in bom.items
        ]

        if component_ids:
            placeholders = ", ".join(
                "?" for _ in component_ids
            )

            rows = connection.execute(
                f"""
                SELECT id FROM components
                WHERE id IN ({placeholders})
                """,
                component_ids,
            ).fetchall()

            existing_ids = {
                row["id"]
                for row in rows
            }

            missing_ids = sorted(
                set(component_ids) - existing_ids
            )

            if missing_ids:
                raise MissingComponentsError(missing_ids)

        connection.execute(
            "DELETE FROM bom_items WHERE project_id = ?",
            (project_id,),
        )

        connection.executemany(
            """
            INSERT INTO bom_items (
                project_id,
                component_id,
                required_quantity
            )
            VALUES (?, ?, ?)
            """,
            [
                (
                    project_id,
                    item.component_id,
                    item.required_quantity,
                )
                for item in bom.items
            ],
        )

        connection.execute(
            """
            UPDATE projects
            SET updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (project_id,),
        )

        return _read_project_detail(
            connection,
            project_id,
        )
