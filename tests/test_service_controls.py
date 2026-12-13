"""Tests for per-key sliding-window request rate limiting."""

import unittest

from app.service_controls import RequestLimiter


class RateLimitTests(unittest.TestCase):
    def test_01_sliding_window_and_key_isolation(self) -> None:
        clock = [100.0]

        limiter = RequestLimiter(
            limit=3,
            window_seconds=60,
            clock=lambda: clock[0],
        )

        self.assertIsNone(limiter.check("client-a"))

        clock[0] = 110.0
        self.assertIsNone(limiter.check("client-a"))

        clock[0] = 120.0
        self.assertIsNone(limiter.check("client-a"))

        clock[0] = 121.0

        self.assertEqual(
            limiter.check("client-a"),
            39,
        )

        self.assertIsNone(limiter.check("client-b"))

        clock[0] = 159.9

        self.assertEqual(
            limiter.check("client-a"),
            1,
        )

        clock[0] = 160.0

        self.assertIsNone(limiter.check("client-a"))

        self.assertEqual(
            limiter.check("client-a"),
            10,
        )

        clock[0] = 220.0

        for _ in range(3):
            self.assertIsNone(
                limiter.check("client-a")
            )

        self.assertEqual(
            limiter.check("client-a"),
            60,
        )

    def test_02_invalid_rate_limit_configuration(self) -> None:
        for limit, window in (
            (0, 60),
            (-1, 60),
            (120, 0),
            (120, -1),
        ):
            with self.subTest(
                limit=limit,
                window=window,
            ):
                with self.assertRaises(ValueError):
                    RequestLimiter(
                        limit=limit,
                        window_seconds=window,
                    )


if __name__ == "__main__":
    unittest.main()
