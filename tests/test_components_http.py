"""Integration tests for the electronic component REST API."""

import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from app.database import database_connection
from app.security import hash_api_key


class ComponentHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.cleanup_temporary, temporary)

        root = Path(temporary.name)
        cls.db_path = root / "test.db"
        keys_file = root / "api-keys.json"
        log_file = root / "uvicorn.log"

        cls.key_a = secrets.token_hex(32)
        cls.key_b = secrets.token_hex(32)

        keys_file.write_text(
            json.dumps({
                "test-client-a": hash_api_key(cls.key_a),
                "test-client-b": hash_api_key(cls.key_b),
            }),
            encoding="utf-8",
        )

        environment = os.environ.copy()
        environment.update({
            "ELECTROSTOCK_DB_PATH": str(cls.db_path),
            "ELECTROSTOCK_API_KEYS_FILE": str(keys_file),
            "ELECTROSTOCK_ALLOWED_ORIGINS": "http://127.0.0.1:5500",
        })

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]

        cls.base_url = f"http://127.0.0.1:{port}"
        cls.opener = build_opener(ProxyHandler({}))

        with log_file.open("wb") as log:
            cls.process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--no-access-log",
                ],
                cwd=Path(__file__).resolve().parent.parent,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=(
                    subprocess.CREATE_NEW_PROCESS_GROUP
                    if os.name == "nt"
                    else 0
                ),
            )

        cls.addClassCleanup(cls.stop_server)

        deadline = time.monotonic() + 20

        while time.monotonic() < deadline:
            if cls.process.poll() is not None:
                break

            try:
                code, body, _ = cls.request("GET", "/health")

                if (
                    code == 200
                    and body == {"status": "ok"}
                    and cls.db_path.is_file()
                    and cls.process.poll() is None
                ):
                    return
            except (URLError, TimeoutError):
                pass

            time.sleep(0.1)

        raise RuntimeError(
            "Test server failed to start:\n"
            + log_file.read_text(encoding="utf-8", errors="replace")
        )

    @classmethod
    def stop_server(cls) -> None:
        if cls.process.poll() is not None:
            return

        try:
            if os.name == "nt":
                cls.process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                cls.process.terminate()

            cls.process.wait(timeout=5)

        except (OSError, subprocess.TimeoutExpired):
            if os.name == "nt" and cls.process.poll() is None:
                subprocess.run(
                    [
                        "taskkill",
                        "/PID",
                        str(cls.process.pid),
                        "/T",
                        "/F",
                    ],
                    capture_output=True,
                    check=False,
                )

            if cls.process.poll() is None:
                cls.process.kill()

            cls.process.wait(timeout=5)

    @staticmethod
    def cleanup_temporary(
        temporary: TemporaryDirectory,
    ) -> None:
        for attempt in range(50):
            try:
                temporary.cleanup()
                return
            except PermissionError:
                if os.name != "nt" or attempt == 49:
                    raise

                time.sleep(0.1)

    @classmethod
    def request(cls, method, path, key=None, payload=None, headers=None):
        request_headers = dict(headers or {})
        data = None

        if key is not None:
            request_headers["X-API-Key"] = key

        if payload is not None:
            request_headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

        request = Request(
            cls.base_url + path,
            data=data,
            headers=request_headers,
            method=method,
        )

        try:
            response = cls.opener.open(request, timeout=5)
        except HTTPError as error:
            response = error

        with response:
            raw = response.read()
            content_type = response.headers.get("Content-Type", "")

            if not raw:
                body = None
            elif "application/json" in content_type:
                body = json.loads(raw)
            else:
                body = raw.decode("utf-8")

            return response.status, body, response.headers

    def setUp(self):
        with database_connection(self.db_path) as connection:
            connection.execute("DELETE FROM components")

        self.component = {
            "name": "Резистор 10 кОм",
            "category": "Резистори",
            "value": "10 kOhm",
            "package": "0805",
            "quantity": 100,
            "low_stock_threshold": 10,
            "storage_location": "A-01",
            "unit_price_minor": 75,
            "currency": "UAH",
            "notes": "Тестовий компонент",
        }

    def create_component(self, **changes):
        code, body, _ = self.request(
            "POST",
            "/components",
            key=self.key_a,
            payload={**self.component, **changes},
        )

        self.assertEqual(code, 201)
        return body

    def get_components(self, **parameters):
        query = urlencode(parameters)
        path = "/components"

        if query:
            path += "?" + query

        code, body, _ = self.request(
            "GET",
            path,
            key=self.key_a,
        )

        self.assertEqual(code, 200)
        return body

    def test_01_authentication_all_routes(self):
        operations = [
            ("GET", "/components", None),
            ("GET", "/components/1", None),
            ("POST", "/components", self.component),
            ("PUT", "/components/1", self.component),
            ("DELETE", "/components/1", None),
        ]

        for method, path, payload in operations:
            for key in (None, "invalid-test-key"):
                with self.subTest(method=method, path=path, missing=key is None):
                    code, body, headers = self.request(
                        method,
                        path,
                        key=key,
                        payload=payload,
                    )

                    self.assertEqual(code, 401)
                    self.assertEqual(
                        body["detail"],
                        "Missing or invalid API key",
                    )
                    self.assertEqual(
                        headers.get("WWW-Authenticate"),
                        "APIKey",
                    )

        self.assertEqual(self.get_components(), [])

    def test_02_crud_lifecycle(self):
        self.assertEqual(self.get_components(), [])

        created = self.create_component()
        component_id = created["id"]
        path = f"/components/{component_id}"

        self.assertGreater(component_id, 0)
        self.assertEqual(created["name"], self.component["name"])
        self.assertFalse(created["low_stock"])

        code, body, _ = self.request(
            "GET",
            path,
            key=self.key_b,
        )

        self.assertEqual(code, 200)
        self.assertEqual(body, created)
        self.assertEqual(self.get_components(), [created])

        changed = {**self.component, "quantity": 3}

        code, updated, _ = self.request(
            "PUT",
            path,
            key=self.key_a,
            payload=changed,
        )

        self.assertEqual(code, 200)
        self.assertEqual(updated["id"], component_id)
        self.assertEqual(updated["quantity"], 3)
        self.assertTrue(updated["low_stock"])
        self.assertEqual(updated["created_at"], created["created_at"])

        with database_connection(self.db_path) as connection:
            row = connection.execute(
                "SELECT quantity FROM components WHERE id = ?",
                (component_id,),
            ).fetchone()

        self.assertEqual(row["quantity"], 3)

        code, body, _ = self.request(
            "DELETE",
            path,
            key=self.key_a,
        )

        self.assertEqual(code, 204)
        self.assertIsNone(body)
        self.assertEqual(self.get_components(), [])

        for method in ("GET", "PUT", "DELETE"):
            with self.subTest(method=method):
                code, body, _ = self.request(
                    method,
                    path,
                    key=self.key_a,
                    payload=changed if method == "PUT" else None,
                )

                self.assertEqual(code, 404)
                self.assertEqual(body["detail"], "Component not found")

    def test_03_search_filters_and_pagination(self):
        first = self.create_component()

        second = self.create_component(
            name="Конденсатор 100 нФ",
            category="Конденсатори",
            quantity=5,
            unit_price_minor=120,
        )

        self.assertEqual(
            self.get_components(search="РЕЗИСТОР"),
            [first],
        )
        self.assertEqual(
            self.get_components(category="конденсатори"),
            [second],
        )
        self.assertEqual(
            self.get_components(low_stock="true"),
            [second],
        )
        self.assertEqual(
            self.get_components(low_stock="false"),
            [first],
        )
        self.assertEqual(
            self.get_components(
                search="0805",
                category="Конденсатори",
                low_stock="true",
            ),
            [second],
        )
        self.assertEqual(
            self.get_components(limit=1, offset=0),
            [second],
        )
        self.assertEqual(
            self.get_components(limit=1, offset=1),
            [first],
        )
        self.assertEqual(
            self.get_components(search="' OR 1=1 --"),
            [],
        )

    def test_04_request_validation(self):
        invalid_payloads = [
            {"name": "   "},
            {"category": ""},
            {"quantity": -1},
            {"quantity": 1.5},
            {"quantity": "100"},
            {"quantity": True},
            {"unit_price_minor": -1},
            {"currency": "XXX"},
            {"unexpected_field": 123},
        ]

        for changes in invalid_payloads:
            with self.subTest(changes=changes):
                code, _, _ = self.request(
                    "POST",
                    "/components",
                    key=self.key_a,
                    payload={**self.component, **changes},
                )

                self.assertEqual(code, 422)

        invalid_paths = [
            "/components/0",
            "/components/-1",
            "/components/9223372036854775808",
            "/components/abc",
            "/components?limit=0",
            "/components?limit=201",
            "/components?offset=-1",
            "/components?low_stock=invalid",
        ]

        for path in invalid_paths:
            with self.subTest(path=path):
                code, _, _ = self.request(
                    "GET",
                    path,
                    key=self.key_a,
                )

                self.assertEqual(code, 422)

        self.assertEqual(self.get_components(), [])

    def test_05_cors_preflight(self):
        for origin, expected in [
            ("http://127.0.0.1:5500", 200),
            ("https://example.com", 400),
        ]:
            with self.subTest(origin=origin):
                code, _, headers = self.request(
                    "OPTIONS",
                    "/components",
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": "POST",
                        "Access-Control-Request-Headers": (
                            "Content-Type, X-API-Key"
                        ),
                    },
                )

                self.assertEqual(code, expected)

                if expected == 200:
                    self.assertEqual(
                        headers.get("Access-Control-Allow-Origin"),
                        origin,
                    )
                else:
                    self.assertIsNone(
                        headers.get("Access-Control-Allow-Origin")
                    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
