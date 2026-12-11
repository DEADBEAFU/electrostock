"""CRUD operations for electronic components."""

from pathlib import Path

from app.database import database_connection
from app.schemas import ComponentInput, ComponentResponse


def list_components(
    db_path: Path,
    search: str | None = None,
    category: str | None = None,
    low_stock: bool | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[ComponentResponse]:
    conditions: list[str] = []
    parameters: list[str | int] = []

    if search:
        conditions.append(
            "("
            "instr(casefold(name), ?) > 0 OR "
            "instr(casefold(category), ?) > 0 OR "
            "instr(casefold(value), ?) > 0 OR "
            "instr(casefold(package), ?) > 0 OR "
            "instr(casefold(storage_location), ?) > 0"
            ")"
        )
        parameters.extend([search.casefold()] * 5)

    if category:
        conditions.append("casefold(category) = ?")
        parameters.append(category.casefold())

    if low_stock is True:
        conditions.append("quantity <= low_stock_threshold")
    elif low_stock is False:
        conditions.append("quantity > low_stock_threshold")

    query = "SELECT * FROM components"

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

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
        ComponentResponse.model_validate(dict(row))
        for row in rows
    ]


def get_component(
    db_path: Path,
    component_id: int,
) -> ComponentResponse | None:
    with database_connection(db_path) as connection:
        row = connection.execute(
            "SELECT * FROM components WHERE id = ?",
            (component_id,),
        ).fetchone()

    if row is None:
        return None

    return ComponentResponse.model_validate(dict(row))


def create_component(
    db_path: Path,
    component: ComponentInput,
) -> ComponentResponse:
    query = """
        INSERT INTO components (
            name, category, value, package, quantity,
            low_stock_threshold, storage_location,
            unit_price_minor, currency, notes
        )
        VALUES (
            :name, :category, :value, :package, :quantity,
            :low_stock_threshold, :storage_location,
            :unit_price_minor, :currency, :notes
        )
        RETURNING *
    """

    with database_connection(db_path) as connection:
        row = connection.execute(
            query,
            component.model_dump(),
        ).fetchone()

        return ComponentResponse.model_validate(dict(row))


def update_component(
    db_path: Path,
    component_id: int,
    component: ComponentInput,
) -> ComponentResponse | None:
    query = """
        UPDATE components
        SET
            name = :name,
            category = :category,
            value = :value,
            package = :package,
            quantity = :quantity,
            low_stock_threshold = :low_stock_threshold,
            storage_location = :storage_location,
            unit_price_minor = :unit_price_minor,
            currency = :currency,
            notes = :notes,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = :id
        RETURNING *
    """

    parameters = component.model_dump()
    parameters["id"] = component_id

    with database_connection(db_path) as connection:
        row = connection.execute(query, parameters).fetchone()

        if row is None:
            return None

        return ComponentResponse.model_validate(dict(row))


def delete_component(
    db_path: Path,
    component_id: int,
) -> bool:
    with database_connection(db_path) as connection:
        cursor = connection.execute(
            "DELETE FROM components WHERE id = ?",
            (component_id,),
        )

        return cursor.rowcount == 1
