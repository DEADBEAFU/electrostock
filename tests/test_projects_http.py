"""Integration tests for projects and bill of materials management."""

import json
import os
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from app.database import (
    CREATE_COMPONENTS_TABLE,
    database_connection,
    initialize_database,
)
from app.project_schemas import BomInput
from app.services import projects as project_service


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_SQLITE_ID = 9223372036854775807


class ProjectHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        temporary = tempfile.TemporaryDirectory(
            prefix="electrostock-project-tests-"
        )
        cls.addClassCleanup(cls.cleanup_temporary, temporary)

        directory = Path(temporary.name)
        cls.db_path = directory / "test.db"

        cls.keys = {
            "test-client-a": secrets.token_hex(32),
            "test-client-b": secrets.token_hex(32),
            "test-rate-client": secrets.token_hex(32),
        }

        from hashlib import sha256

        key_file = directory / "api-keys.json"
        key_file.write_text(
            json.dumps(
                {
                    key_id: sha256(key.encode("utf-8")).hexdigest()
                    for key_id, key in cls.keys.items()
                }
            ),
            encoding="utf-8",
        )

        with socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM,
        ) as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]

        cls.base_url = f"http://127.0.0.1:{port}"
        cls.opener = build_opener(ProxyHandler({}))

        environment = os.environ.copy()
        environment.update(
            {
                "ELECTROSTOCK_DB_PATH": str(cls.db_path),
                "ELECTROSTOCK_API_KEYS_FILE": str(key_file),
                "ELECTROSTOCK_ALLOWED_ORIGINS": "http://127.0.0.1:5500",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )

        log_path = directory / "server.log"
        cls.log_path = log_path
        log_file = log_path.open("wb")
        cls.addClassCleanup(log_file.close)

        cls.server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--workers",
                "1",
                "--no-access-log",
            ],
            cwd=PROJECT_ROOT,
            env=environment,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            creationflags=(
                subprocess.CREATE_NEW_PROCESS_GROUP
                if os.name == "nt"
                else 0
            ),
        )

        cls.addClassCleanup(cls.stop_server)

        deadline = time.monotonic() + 15

        while time.monotonic() < deadline:
            if cls.server.poll() is not None:
                break

            try:
                with cls.opener.open(
                    f"{cls.base_url}/health",
                    timeout=1,
                ) as response:
                    if response.status == 200:
                        return
            except (URLError, OSError):
                time.sleep(0.1)

        raise RuntimeError(
            "Test server failed to start:\n"
            + log_path.read_text(
                encoding="utf-8",
                errors="replace",
            )
        )

    @classmethod
    def stop_server(cls) -> None:
        if cls.server.poll() is not None:
            return

        try:
            if os.name == "nt":
                cls.server.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                cls.server.terminate()

            cls.server.wait(timeout=5)

        except (OSError, subprocess.TimeoutExpired):
            if os.name == "nt":
                subprocess.run(
                    [
                        "taskkill",
                        "/PID",
                        str(cls.server.pid),
                        "/T",
                        "/F",
                    ],
                    capture_output=True,
                    check=False,
                )

            if cls.server.poll() is None:
                cls.server.kill()

            cls.server.wait(timeout=5)

    @staticmethod
    def cleanup_temporary(
        temporary: tempfile.TemporaryDirectory,
    ) -> None:
        for attempt in range(50):
            try:
                temporary.cleanup()
                return
            except PermissionError:
                if os.name != "nt" or attempt == 49:
                    raise

                time.sleep(0.1)

    def setUp(self) -> None:
        with database_connection(self.db_path) as connection:
            connection.execute("DELETE FROM projects")
            connection.execute("DELETE FROM components")

    def request(
        self,
        method: str,
        path: str,
        payload=None,
        *,
        expected_status: int = 200,
        key_id: str | None = "test-client-a",
    ):
        headers = {"Accept": "application/json"}
        data = None

        if key_id is not None:
            headers["X-API-Key"] = self.keys.get(
                key_id,
                "invalid-test-key",
            )

        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

        request = Request(
            self.base_url + path,
            data=data,
            headers=headers,
            method=method,
        )

        try:
            response = self.opener.open(request, timeout=5)
        except HTTPError as exc:
            response = exc

        with response:
            status_code = response.code
            raw = response.read()

            self.assertEqual(
                status_code,
                expected_status,
                f"{method} {path}: {raw!r}",
            )

            if expected_status == 401:
                self.assertEqual(
                    response.headers.get("WWW-Authenticate"),
                    "APIKey",
                )

        if expected_status == 204:
            self.assertEqual(raw, b"")
            return None

        return json.loads(raw.decode("utf-8")) if raw else None

    def create_component(
        self,
        name: str = "Test component",
        quantity: int = 100,
    ) -> int:
        result = self.request(
            "POST",
            "/components",
            {
                "name": name,
                "category": "Test category",
                "quantity": quantity,
                "low_stock_threshold": 5,
                "unit_price_minor": 125,
                "currency": "UAH",
            },
            expected_status=201,
        )

        return result["id"]

    def create_project(
        self,
        name: str = "Test project",
        description: str = "",
    ) -> int:
        result = self.request(
            "POST",
            "/projects",
            {
                "name": name,
                "description": description,
            },
            expected_status=201,
        )

        return result["id"]

    def test_01_authentication_all_project_routes(self) -> None:
        component_id = self.create_component()
        project_id = self.create_project()

        routes = [
            ("GET", "/projects", None),
            (
                "POST",
                "/projects",
                {"name": "Unauthorized project"},
            ),
            (
                "GET",
                f"/projects/{project_id}",
                None,
            ),
            (
                "PUT",
                f"/projects/{project_id}",
                {"name": "Unauthorized update"},
            ),
            (
                "DELETE",
                f"/projects/{project_id}",
                None,
            ),
            (
                "PUT",
                f"/projects/{project_id}/bom",
                {
                    "items": [
                        {
                            "component_id": component_id,
                            "required_quantity": 2,
                        }
                    ]
                },
            ),
        ]

        for method, path, payload in routes:
            for key_id in (None, "invalid"):
                with self.subTest(
                    method=method,
                    path=path,
                    key_id=key_id,
                ):
                    self.request(
                        method,
                        path,
                        payload,
                        expected_status=401,
                        key_id=key_id,
                    )

        projects = self.request(
            "GET",
            "/projects",
            key_id="test-client-b",
        )

        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0]["name"], "Test project")

        detail = self.request(
            "GET",
            f"/projects/{project_id}",
        )

        self.assertEqual(detail["bom"], [])

    def test_02_project_crud_lifecycle(self) -> None:
        project_id = self.create_project(
            "  Sensor board  ",
            "  Initial description  ",
        )

        detail = self.request(
            "GET",
            f"/projects/{project_id}",
        )

        self.assertEqual(detail["name"], "Sensor board")
        self.assertEqual(
            detail["description"],
            "Initial description",
        )
        self.assertEqual(detail["bom"], [])

        updated = self.request(
            "PUT",
            f"/projects/{project_id}",
            {
                "name": "Updated sensor board",
                "description": "Updated description",
            },
        )

        self.assertEqual(updated["id"], project_id)
        self.assertEqual(
            updated["name"],
            "Updated sensor board",
        )
        self.assertEqual(
            updated["created_at"],
            detail["created_at"],
        )

        persisted = self.request(
            "GET",
            f"/projects/{project_id}",
            key_id="test-client-b",
        )

        self.assertEqual(
            persisted["description"],
            "Updated description",
        )

        self.request(
            "DELETE",
            f"/projects/{project_id}",
            expected_status=204,
        )

        self.request(
            "GET",
            f"/projects/{project_id}",
            expected_status=404,
        )

        self.assertEqual(
            self.request("GET", "/projects"),
            [],
        )

    def test_03_project_search_and_pagination(self) -> None:
        first_id = self.create_project(
            "Контролер температури",
            "Вимірювання температури",
        )

        second_id = self.create_project(
            "Блок живлення",
            "Стабілізація напруги",
        )

        third_id = self.create_project(
            "Модуль індикації",
            "Контролер світлодіодів",
        )

        query = urlencode({"search": "КОНТРОЛЕР"})
        results = self.request(
            "GET",
            f"/projects?{query}",
        )

        self.assertEqual(
            [item["id"] for item in results],
            [third_id, first_id],
        )

        first_page = self.request(
            "GET",
            "/projects?limit=2&offset=0",
        )

        second_page = self.request(
            "GET",
            "/projects?limit=2&offset=2",
        )

        self.assertEqual(
            [item["id"] for item in first_page],
            [third_id, second_id],
        )

        self.assertEqual(
            [item["id"] for item in second_page],
            [first_id],
        )

        query = urlencode({"search": "' OR 1=1 --"})

        self.assertEqual(
            self.request("GET", f"/projects?{query}"),
            [],
        )

    def test_04_bom_replacement_and_atomicity(self) -> None:
        first_id = self.create_component("Resistor", 100)
        second_id = self.create_component("Capacitor", 25)
        project_id = self.create_project()

        path = f"/projects/{project_id}/bom"

        initial = {
            "items": [
                {
                    "component_id": first_id,
                    "required_quantity": 4,
                },
                {
                    "component_id": second_id,
                    "required_quantity": 2,
                },
            ]
        }

        result = self.request("PUT", path, initial)

        self.assertEqual(len(result["bom"]), 2)
        self.assertEqual(
            result["bom"][0]["component"]["quantity"],
            100,
        )
        self.assertEqual(
            result["bom"][0]["required_quantity"],
            4,
        )

        original_bom = result["bom"]

        invalid = {
            "items": [
                {
                    "component_id": first_id,
                    "required_quantity": 8,
                },
                {
                    "component_id": MAX_SQLITE_ID,
                    "required_quantity": 1,
                },
            ]
        }

        self.request(
            "PUT",
            path,
            invalid,
            expected_status=422,
        )

        persisted = self.request(
            "GET",
            f"/projects/{project_id}",
        )

        self.assertEqual(persisted["bom"], original_bom)

        replacement = {
            "items": [
                {
                    "component_id": second_id,
                    "required_quantity": 6,
                }
            ]
        }

        result = self.request("PUT", path, replacement)

        self.assertEqual(len(result["bom"]), 1)
        self.assertEqual(
            result["bom"][0]["component_id"],
            second_id,
        )
        self.assertEqual(
            result["bom"][0]["required_quantity"],
            6,
        )

        cleared = self.request(
            "PUT",
            path,
            {"items": []},
        )

        self.assertEqual(cleared["bom"], [])

        component = self.request(
            "GET",
            f"/components/{second_id}",
        )

        self.assertEqual(component["quantity"], 25)

    def test_05_project_and_bom_validation(self) -> None:
        project_id = self.create_project()
        component_id = self.create_component()

        invalid_projects = [
            {},
            {"name": "   "},
            {"name": "x" * 121},
            {"name": "Valid", "description": "x" * 1001},
            {"name": "Valid", "unexpected": True},
        ]

        for payload in invalid_projects:
            with self.subTest(payload=payload):
                self.request(
                    "POST",
                    "/projects",
                    payload,
                    expected_status=422,
                )

        path = f"/projects/{project_id}/bom"

        for quantity in (0, -1, 1.5, "2", True, 1000001):
            with self.subTest(quantity=quantity):
                self.request(
                    "PUT",
                    path,
                    {
                        "items": [
                            {
                                "component_id": component_id,
                                "required_quantity": quantity,
                            }
                        ]
                    },
                    expected_status=422,
                )

        item = {
            "component_id": component_id,
            "required_quantity": 1,
        }

        self.request(
            "PUT",
            path,
            {"items": [item, item]},
            expected_status=422,
        )

        self.request(
            "PUT",
            path,
            {
                "items": [
                    {
                        "component_id": number,
                        "required_quantity": 1,
                    }
                    for number in range(1, 202)
                ]
            },
            expected_status=422,
        )

        self.request(
            "PUT",
            path,
            {
                "items": [
                    {
                        "component_id": 0,
                        "required_quantity": 1,
                    }
                ]
            },
            expected_status=422,
        )

        self.request(
            "GET",
            "/projects?limit=201",
            expected_status=422,
        )

        self.request(
            "GET",
            "/projects/0",
            expected_status=422,
        )

        missing = f"/projects/{MAX_SQLITE_ID}"

        self.request(
            "GET",
            missing,
            expected_status=404,
        )

        self.request(
            "PUT",
            missing,
            {"name": "Missing"},
            expected_status=404,
        )

        self.request(
            "DELETE",
            missing,
            expected_status=404,
        )

        self.request(
            "PUT",
            f"{missing}/bom",
            {"items": []},
            expected_status=404,
        )

    def test_06_foreign_keys_restrict_and_cascade(self) -> None:
        component_id = self.create_component()
        first_id = self.create_project("First project")
        second_id = self.create_project("Second project")

        bom = {
            "items": [
                {
                    "component_id": component_id,
                    "required_quantity": 3,
                }
            ]
        }

        for project_id in (first_id, second_id):
            self.request(
                "PUT",
                f"/projects/{project_id}/bom",
                bom,
            )

        component_path = f"/components/{component_id}"

        result = self.request(
            "DELETE",
            component_path,
            expected_status=409,
        )

        self.assertEqual(
            result["detail"],
            "Component is used in a project BOM",
        )

        self.request(
            "DELETE",
            f"/projects/{first_id}",
            expected_status=204,
        )

        self.request(
            "DELETE",
            component_path,
            expected_status=409,
        )

        self.request(
            "DELETE",
            f"/projects/{second_id}",
            expected_status=204,
        )

        self.request("GET", component_path)

        with database_connection(self.db_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM bom_items"
            ).fetchone()[0]

            self.assertEqual(count, 0)

            violations = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            self.assertEqual(violations, [])

        self.request(
            "DELETE",
            component_path,
            expected_status=204,
        )

    def test_07_assembly_analysis_http(self) -> None:
        component_id = self.create_component(
            "Analysis component",
            5,
        )

        project_id = self.create_project(
            "Analysis project"
        )

        self.request(
            "PUT",
            f"/projects/{project_id}/bom",
            {
                "items": [
                    {
                        "component_id": component_id,
                        "required_quantity": 2,
                    }
                ]
            },
        )

        path = f"/projects/{project_id}/analysis"

        for key_id in (None, "invalid"):
            self.request(
                "GET",
                path,
                expected_status=401,
                key_id=key_id,
            )

        result = self.request(
            "GET",
            f"{path}?quantity=4",
            key_id="test-client-b",
        )

        self.assertEqual(result["project_id"], project_id)
        self.assertEqual(result["target_quantity"], 4)
        self.assertFalse(result["bom_empty"])
        self.assertFalse(result["can_fulfill"])
        self.assertEqual(result["maximum_devices"], 2)
        self.assertEqual(result["shortage_component_types"], 1)
        self.assertEqual(result["total_cost_uah"], "10.00")
        self.assertEqual(result["purchase_cost_uah"], "3.75")

        self.assertEqual(
            result["items"][0]["required_quantity"],
            8,
        )

        self.assertEqual(
            result["items"][0]["deficit_quantity"],
            3,
        )

        self.assertEqual(
            result["exchange_rates"]["status"],
            "not_required",
        )

        for quantity in ("0", "-1", "1.5", "10001"):
            with self.subTest(quantity=quantity):
                self.request(
                    "GET",
                    f"{path}?quantity={quantity}",
                    expected_status=422,
                )

        self.request(
            "GET",
            f"/projects/{MAX_SQLITE_ID}/analysis",
            expected_status=404,
        )

        component = self.request(
            "GET",
            f"/components/{component_id}",
        )

        self.assertEqual(component["quantity"], 5)

    def test_08_service_controls_http(self) -> None:
        from app.service_controls import RATE_LIMIT
        from app.version import (
            APP_VERSION,
            resolve_git_revision,
        )

        version = self.request(
            "GET",
            "/version",
            key_id=None,
        )

        self.assertEqual(
            version["version"],
            APP_VERSION,
        )

        self.assertNotEqual(
            version["git_commit"],
            "unknown",
        )

        self.assertEqual(
            version["git_commit"],
            resolve_git_revision(),
        )

        key_id = "test-rate-client"

        for _ in range(RATE_LIMIT):
            self.request(
                "GET",
                "/auth/check",
                key_id=key_id,
            )

        request = Request(
            self.base_url + "/projects",
            headers={
                "X-API-Key": self.keys[key_id],
                "Origin": "http://127.0.0.1:5500",
            },
            method="GET",
        )

        with self.assertRaises(HTTPError) as caught:
            self.opener.open(request, timeout=5)

        with caught.exception as response:
            self.assertEqual(response.code, 429)

            retry_after = int(
                response.headers["Retry-After"]
            )

            self.assertGreaterEqual(retry_after, 1)
            self.assertLessEqual(retry_after, 60)

            self.assertEqual(
                json.loads(response.read())["detail"],
                "API key rate limit exceeded",
            )

            self.assertEqual(
                response.headers.get(
                    "Access-Control-Allow-Origin"
                ),
                "http://127.0.0.1:5500",
            )

            exposed = response.headers.get(
                "Access-Control-Expose-Headers",
                "",
            ).lower()

            self.assertIn("retry-after", exposed)

        self.request(
            "GET",
            "/projects",
            key_id="test-client-b",
        )

        self.request(
            "GET",
            "/projects",
            expected_status=401,
            key_id="invalid",
        )

        project_id = self.create_project(
            "Audit test project"
        )

        self.request(
            "GET",
            f"/projects/{project_id}?audit_probe=hidden-marker",
            key_id="test-client-b",
        )

        self.request(
            "GET",
            "/version",
            key_id=None,
        )

        deadline = time.monotonic() + 3
        expected_records = {
            ("test-rate-client", "GET", "/projects", 429),
            ("test-client-b", "GET", "/projects", 200),
            (None, "GET", "/projects", 401),
            (
                "test-client-b",
                "GET",
                "/projects/{project_id}",
                200,
            ),
        }

        observed_records = set()
        records = []
        log_text = ""

        while time.monotonic() < deadline:
            log_text = self.log_path.read_text(
                encoding="utf-8",
                errors="replace",
            )

            records = []

            for line in log_text.splitlines():
                marker = '{"event":"http_request"'
                position = line.find(marker)

                if position == -1:
                    continue

                try:
                    record = json.loads(line[position:])
                except json.JSONDecodeError:
                    continue

                records.append(record)

            observed_records = {
                (
                    record["key_id"],
                    record["method"],
                    record["endpoint"],
                    record["status"],
                )
                for record in records
            }

            if expected_records <= observed_records:
                break

            time.sleep(0.05)

        self.assertTrue(
            expected_records <= observed_records,
            observed_records,
        )

        for record in records:
            self.assertIn("timestamp", record)
            self.assertIn("duration_ms", record)

        for secret in self.keys.values():
            self.assertNotIn(secret, log_text)

        self.assertNotIn("hidden-marker", log_text)


class ProjectDatabaseTests(unittest.TestCase):
    def test_07_lab5_database_migration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "legacy.db"

            with database_connection(db_path) as connection:
                connection.execute(CREATE_COMPONENTS_TABLE)

                connection.execute(
                    """
                    INSERT INTO components (
                        name, category, quantity, unit_price_minor
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    ("Legacy component", "Test", 120, 80),
                )

                original = dict(
                    connection.execute(
                        "SELECT * FROM components"
                    ).fetchone()
                )

            initialize_database(db_path)
            initialize_database(db_path)

            with database_connection(db_path) as connection:
                tables = {
                    row["name"]: row["strict"]
                    for row in connection.execute(
                        "PRAGMA table_list"
                    )
                    if row["name"] in (
                        "components",
                        "projects",
                        "bom_items",
                    )
                }

                self.assertEqual(
                    tables,
                    {
                        "components": 1,
                        "projects": 1,
                        "bom_items": 1,
                    },
                )

                current = dict(
                    connection.execute(
                        "SELECT * FROM components"
                    ).fetchone()
                )

                self.assertEqual(current, original)

                self.assertEqual(
                    connection.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0],
                    1,
                )

                self.assertEqual(
                    connection.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0],
                    "ok",
                )

                self.assertEqual(
                    connection.execute(
                        "PRAGMA foreign_key_check"
                    ).fetchall(),
                    [],
                )

    def test_08_bom_transaction_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "rollback.db"
            initialize_database(db_path)

            with database_connection(db_path) as connection:
                connection.executemany(
                    """
                    INSERT INTO components (
                        id, name, category, unit_price_minor
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    [
                        (1, "First component", "Test", 100),
                        (2, "Second component", "Test", 100),
                        (3, "Third component", "Test", 100),
                    ],
                )

                connection.execute(
                    """
                    INSERT INTO projects (id, name)
                    VALUES (1, 'Rollback project')
                    """
                )

            original = BomInput.model_validate(
                {
                    "items": [
                        {
                            "component_id": 1,
                            "required_quantity": 4,
                        }
                    ]
                }
            )

            project_service.replace_bom(
                db_path,
                1,
                original,
            )

            with database_connection(db_path) as connection:
                connection.execute(
                    """
                    CREATE TRIGGER force_bom_failure
                    BEFORE INSERT ON bom_items
                    WHEN NEW.component_id = 3
                    BEGIN
                        SELECT RAISE(
                            ABORT,
                            'Forced test failure'
                        );
                    END
                    """
                )

            replacement = BomInput.model_validate(
                {
                    "items": [
                        {
                            "component_id": 2,
                            "required_quantity": 8,
                        },
                        {
                            "component_id": 3,
                            "required_quantity": 10,
                        },
                    ]
                }
            )

            with self.assertRaises(sqlite3.IntegrityError):
                project_service.replace_bom(
                    db_path,
                    1,
                    replacement,
                )

            result = project_service.get_project(db_path, 1)

            self.assertIsNotNone(result)
            self.assertEqual(len(result.bom), 1)
            self.assertEqual(result.bom[0].component_id, 1)
            self.assertEqual(result.bom[0].required_quantity, 4)

            with database_connection(db_path) as connection:
                self.assertEqual(
                    connection.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0],
                    "ok",
                )


if __name__ == "__main__":
    unittest.main()
