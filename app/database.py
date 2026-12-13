"""SQLite database initialization and connection management."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

CREATE_COMPONENTS_TABLE = """
CREATE TABLE IF NOT EXISTS components (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL
        CHECK (length(trim(name)) BETWEEN 1 AND 120),
    category TEXT NOT NULL
        CHECK (length(trim(category)) BETWEEN 1 AND 80),
    value TEXT NOT NULL DEFAULT ''
        CHECK (length(value) <= 120),
    package TEXT NOT NULL DEFAULT ''
        CHECK (length(package) <= 80),
    quantity INTEGER NOT NULL DEFAULT 0
        CHECK (quantity BETWEEN 0 AND 1000000),
    low_stock_threshold INTEGER NOT NULL DEFAULT 0
        CHECK (low_stock_threshold BETWEEN 0 AND 1000000),
    storage_location TEXT NOT NULL DEFAULT ''
        CHECK (length(storage_location) <= 120),
    unit_price_minor INTEGER NOT NULL
        CHECK (unit_price_minor BETWEEN 0 AND 1000000000),
    currency TEXT NOT NULL DEFAULT 'UAH'
        CHECK (currency IN ('UAH', 'USD', 'EUR')),
    notes TEXT NOT NULL DEFAULT ''
        CHECK (length(notes) <= 1000),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT
"""

CREATE_PROJECTS_TABLE = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL
        CHECK (length(trim(name)) BETWEEN 1 AND 120),
    description TEXT NOT NULL DEFAULT ''
        CHECK (length(description) <= 1000),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT
"""

CREATE_BOM_ITEMS_TABLE = """
CREATE TABLE IF NOT EXISTS bom_items (
    project_id INTEGER NOT NULL,
    component_id INTEGER NOT NULL,
    required_quantity INTEGER NOT NULL
        CHECK (required_quantity BETWEEN 1 AND 1000000),
    PRIMARY KEY (project_id, component_id),
    FOREIGN KEY (project_id)
        REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (component_id)
        REFERENCES components(id) ON DELETE RESTRICT
) STRICT
"""

CREATE_BOM_COMPONENT_INDEX = """
CREATE INDEX IF NOT EXISTS idx_bom_items_component_id
ON bom_items(component_id)
"""


@contextmanager
def database_connection(
    db_path: Path,
) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(db_path, timeout=5.0)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

        with connection:
            yield connection


def initialize_database(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with database_connection(db_path) as connection:
        connection.execute("BEGIN")
        connection.execute(CREATE_COMPONENTS_TABLE)
        connection.execute(CREATE_PROJECTS_TABLE)
        connection.execute(CREATE_BOM_ITEMS_TABLE)
        connection.execute(CREATE_BOM_COMPONENT_INDEX)
