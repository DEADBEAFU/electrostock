"""Tests for assembly calculations and NBU exchange rate caching."""

import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from app.database import (
    database_connection,
    initialize_database,
)
from app.services import analysis, exchange_rates
from app.services.exchange_rates import (
    ExchangeRateCache,
    RateResult,
    RateSnapshot,
)


def sample_snapshot() -> RateSnapshot:
    return RateSnapshot(
        usd_uah=Decimal("40.00"),
        eur_uah=Decimal("50.00"),
        exchange_date=date(2026, 12, 14),
        fetched_at=datetime(
            2026, 12, 13, 10, 0, tzinfo=UTC
        ),
    )


class ExchangeRateTests(unittest.TestCase):
    def test_01_parse_nbu_response(self) -> None:
        result = exchange_rates.parse_rates(
            [
                {
                    "cc": "USD",
                    "rate": Decimal("40.1234"),
                    "exchangedate": "14.12.2026",
                },
                {
                    "cc": "EUR",
                    "rate": Decimal("50.5678"),
                    "exchangedate": "14.12.2026",
                },
                {
                    "cc": "GBP",
                    "rate": Decimal("60.1234"),
                    "exchangedate": "14.12.2026",
                },
            ]
        )

        self.assertEqual(
            result.usd_uah,
            Decimal("40.1234"),
        )
        self.assertEqual(
            result.eur_uah,
            Decimal("50.5678"),
        )
        self.assertEqual(
            result.exchange_date,
            date(2026, 12, 14),
        )
        self.assertEqual(
            result.get_rate("UAH"),
            Decimal("1"),
        )

    def test_02_invalid_nbu_response(self) -> None:
        usd = {
            "cc": "USD",
            "rate": Decimal("40.00"),
            "exchangedate": "14.12.2026",
        }

        eur = {
            "cc": "EUR",
            "rate": Decimal("50.00"),
            "exchangedate": "14.12.2026",
        }

        invalid_payloads = [
            {},
            [],
            [usd],
            [usd, eur, usd],
            [usd, {**eur, "rate": 0}],
            [usd, {**eur, "rate": -1}],
            [usd, {**eur, "rate": "NaN"}],
            [usd, {**eur, "rate": "Infinity"}],
            [usd, {**eur, "rate": 10001}],
            [usd, {**eur, "exchangedate": "invalid"}],
            [usd, {**eur, "exchangedate": "15.12.2026"}],
        ]

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    exchange_rates.parse_rates(payload)

    def test_03_cache_expiration_and_stale_fallback(self) -> None:
        cache = ExchangeRateCache()
        snapshot = sample_snapshot()
        clock = [100.0]

        with (
            patch.object(
                exchange_rates.time,
                "monotonic",
                side_effect=lambda: clock[0],
            ),
            patch.object(
                exchange_rates,
                "fetch_rates",
                side_effect=[
                    snapshot,
                    OSError("Simulated NBU outage"),
                    OSError("Simulated NBU outage"),
                ],
            ) as fetch,
        ):
            first = cache.get()
            self.assertEqual(first.status, "fresh")
            self.assertEqual(first.snapshot, snapshot)

            clock[0] += 10

            second = cache.get()
            self.assertEqual(second.status, "cached")
            self.assertEqual(second.snapshot, snapshot)
            self.assertEqual(fetch.call_count, 1)

            clock[0] = 100 + exchange_rates.CACHE_TTL

            stale = cache.get()
            self.assertEqual(stale.status, "stale")
            self.assertEqual(stale.snapshot, snapshot)
            self.assertEqual(fetch.call_count, 2)

            clock[0] += 1

            self.assertEqual(cache.get().status, "stale")
            self.assertEqual(fetch.call_count, 2)

            clock[0] = (
                100 + exchange_rates.MAX_STALE_AGE + 1
            )

            expired = cache.get()

            self.assertEqual(
                expired.status,
                "unavailable",
            )
            self.assertIsNone(expired.snapshot)
            self.assertEqual(fetch.call_count, 3)

    def test_04_cold_cache_failure_and_recovery(self) -> None:
        cache = ExchangeRateCache()
        snapshot = sample_snapshot()
        clock = [100.0]

        with (
            patch.object(
                exchange_rates.time,
                "monotonic",
                side_effect=lambda: clock[0],
            ),
            patch.object(
                exchange_rates,
                "fetch_rates",
                side_effect=[
                    OSError("Simulated NBU outage"),
                    snapshot,
                ],
            ) as fetch,
        ):
            result = cache.get()

            self.assertEqual(
                result.status,
                "unavailable",
            )
            self.assertIsNone(result.snapshot)

            clock[0] += 1

            self.assertEqual(
                cache.get().status,
                "unavailable",
            )
            self.assertEqual(fetch.call_count, 1)

            clock[0] = (
                100 + exchange_rates.RETRY_INTERVAL
            )

            recovered = cache.get()

            self.assertEqual(recovered.status, "fresh")
            self.assertEqual(recovered.snapshot, snapshot)
            self.assertEqual(fetch.call_count, 2)


class AssemblyAnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(
            prefix="electrostock-analysis-tests-"
        )
        self.addCleanup(temporary.cleanup)

        self.db_path = Path(temporary.name) / "test.db"

        initialize_database(self.db_path)

        with database_connection(self.db_path) as connection:
            connection.executemany(
                """
                INSERT INTO components (
                    id, name, category, quantity,
                    unit_price_minor, currency
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (1, "Resistor", "Test", 100, 75, "UAH"),
                    (2, "Capacitor", "Test", 5, 135, "UAH"),
                    (3, "Controller", "Test", 0, 250, "USD"),
                    (4, "Sensor", "Test", 2, 199, "EUR"),
                ],
            )

            connection.execute(
                """
                INSERT INTO projects (id, name)
                VALUES (1, 'Test device')
                """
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
                    (1, 1, 4),
                    (1, 2, 2),
                    (1, 3, 1),
                    (1, 4, 1),
                ],
            )

    def test_05_decimal_rounding(self) -> None:
        snapshot = RateSnapshot(
            usd_uah=Decimal("40.1234"),
            eur_uah=Decimal("50.5678"),
            exchange_date=date(2026, 12, 14),
            fetched_at=datetime.now(UTC),
        )

        rates = RateResult(
            status="fresh",
            snapshot=snapshot,
        )

        self.assertEqual(
            analysis.calculate_cost(250, 3, "USD", rates),
            Decimal("300.93"),
        )

        self.assertEqual(
            analysis.calculate_cost(199, 3, "EUR", rates),
            Decimal("301.89"),
        )

        self.assertEqual(
            analysis.calculate_cost(75, 12, "UAH", rates),
            Decimal("9.00"),
        )

    def test_06_mixed_currency_assembly_analysis(self) -> None:
        rates = RateResult(
            status="fresh",
            snapshot=sample_snapshot(),
        )

        with patch.object(
            analysis.exchange_rate_cache,
            "get",
            return_value=rates,
        ) as fetch:
            result = analysis.analyze_project(
                self.db_path,
                1,
                3,
            )

        fetch.assert_called_once_with()

        self.assertIsNotNone(result)
        self.assertFalse(result.bom_empty)
        self.assertFalse(result.can_fulfill)
        self.assertEqual(result.target_quantity, 3)
        self.assertEqual(result.maximum_devices, 0)
        self.assertEqual(result.total_component_types, 4)
        self.assertEqual(result.shortage_component_types, 3)

        self.assertEqual(
            [item.required_quantity for item in result.items],
            [12, 6, 3, 3],
        )

        self.assertEqual(
            [item.deficit_quantity for item in result.items],
            [0, 1, 3, 1],
        )

        self.assertEqual(
            result.total_cost_uah,
            Decimal("615.60"),
        )

        self.assertEqual(
            result.purchase_cost_uah,
            Decimal("400.85"),
        )

        self.assertEqual(
            result.exchange_rates.source,
            "NBU",
        )

        with database_connection(self.db_path) as connection:
            stock = connection.execute(
                """
                SELECT quantity
                FROM components
                ORDER BY id
                """
            ).fetchall()

        self.assertEqual(
            [row["quantity"] for row in stock],
            [100, 5, 0, 2],
        )

    def test_07_unavailable_exchange_rates(self) -> None:
        with patch.object(
            analysis.exchange_rate_cache,
            "get",
            return_value=RateResult(status="unavailable"),
        ):
            result = analysis.analyze_project(
                self.db_path,
                1,
                3,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result.maximum_devices, 0)
        self.assertEqual(result.shortage_component_types, 3)
        self.assertIsNone(result.total_cost_uah)
        self.assertIsNone(result.purchase_cost_uah)

        self.assertEqual(
            result.items[0].total_cost_uah,
            Decimal("9.00"),
        )

        self.assertEqual(
            result.items[1].purchase_cost_uah,
            Decimal("1.35"),
        )

        self.assertIsNone(
            result.items[2].total_cost_uah
        )

        self.assertIsNone(
            result.items[3].total_cost_uah
        )

        self.assertEqual(
            result.exchange_rates.status,
            "unavailable",
        )

    def test_08_empty_bom_and_local_currency(self) -> None:
        with database_connection(self.db_path) as connection:
            connection.execute("DELETE FROM bom_items")

        with patch.object(
            analysis.exchange_rate_cache,
            "get",
        ) as fetch:
            empty = analysis.analyze_project(
                self.db_path,
                1,
                10,
            )

            self.assertIsNotNone(empty)
            self.assertTrue(empty.bom_empty)
            self.assertFalse(empty.can_fulfill)
            self.assertEqual(empty.maximum_devices, 0)
            self.assertEqual(empty.items, [])

            self.assertEqual(
                empty.total_cost_uah,
                Decimal("0.00"),
            )

            with database_connection(
                self.db_path
            ) as connection:
                connection.execute(
                    """
                    INSERT INTO bom_items (
                        project_id,
                        component_id,
                        required_quantity
                    )
                    VALUES (1, 1, 4)
                    """
                )

            result = analysis.analyze_project(
                self.db_path,
                1,
                10,
            )

            missing = analysis.analyze_project(
                self.db_path,
                999,
                1,
            )

            fetch.assert_not_called()

        self.assertIsNotNone(result)
        self.assertIsNone(missing)
        self.assertTrue(result.can_fulfill)
        self.assertEqual(result.maximum_devices, 25)
        self.assertEqual(result.shortage_component_types, 0)

        self.assertEqual(
            result.total_cost_uah,
            Decimal("30.00"),
        )

        self.assertEqual(
            result.purchase_cost_uah,
            Decimal("0.00"),
        )

        self.assertEqual(
            result.exchange_rates.status,
            "not_required",
        )


if __name__ == "__main__":
    unittest.main()
