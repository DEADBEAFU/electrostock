"""Official NBU exchange rates with a thread-safe in-memory cache."""

import json
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from http.client import HTTPException
from threading import Lock
from typing import Literal
from urllib.request import Request, urlopen

NBU_URL = (
    "https://bank.gov.ua/NBUStatService/"
    "v1/statdirectory/exchange?json"
)

REQUEST_TIMEOUT = 5
CACHE_TTL = 300
RETRY_INTERVAL = 30
MAX_STALE_AGE = 86400
MAX_RESPONSE_BYTES = 256000

RateStatus = Literal[
    "fresh",
    "cached",
    "stale",
    "unavailable",
    "not_required",
]


@dataclass(frozen=True, slots=True)
class RateSnapshot:
    usd_uah: Decimal
    eur_uah: Decimal
    exchange_date: date
    fetched_at: datetime

    def get_rate(self, currency: str) -> Decimal:
        if currency == "UAH":
            return Decimal("1")

        if currency == "USD":
            return self.usd_uah

        if currency == "EUR":
            return self.eur_uah

        raise ValueError("Unsupported currency")


@dataclass(frozen=True, slots=True)
class RateResult:
    status: RateStatus
    snapshot: RateSnapshot | None = None


def parse_rates(payload: object) -> RateSnapshot:
    if not isinstance(payload, list):
        raise ValueError("Invalid NBU response")

    rates: dict[str, Decimal] = {}
    dates: dict[str, date] = {}

    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Invalid NBU currency entry")

        currency = item.get("cc")

        if currency not in ("USD", "EUR"):
            continue

        if currency in rates:
            raise ValueError("Duplicate NBU currency entry")

        rate = Decimal(str(item["rate"]))

        if (
            not rate.is_finite()
            or rate <= 0
            or rate > 10000
            or rate.as_tuple().exponent < -10
        ):
            raise ValueError("Invalid NBU exchange rate")

        exchange_date = datetime.strptime(
            item["exchangedate"],
            "%d.%m.%Y",
        ).date()

        rates[currency] = rate
        dates[currency] = exchange_date

    if set(rates) != {"USD", "EUR"}:
        raise ValueError("Required NBU currencies are missing")

    if dates["USD"] != dates["EUR"]:
        raise ValueError("Inconsistent NBU exchange dates")

    return RateSnapshot(
        usd_uah=rates["USD"],
        eur_uah=rates["EUR"],
        exchange_date=dates["USD"],
        fetched_at=datetime.now(UTC),
    )


def fetch_rates() -> RateSnapshot:
    request = Request(
        NBU_URL,
        headers={
            "Accept": "application/json",
            "User-Agent": "ElectroStock/1.0",
        },
    )

    with urlopen(
        request,
        timeout=REQUEST_TIMEOUT,
    ) as response:
        if response.status != 200:
            raise ValueError("Unexpected NBU HTTP status")

        raw = response.read(MAX_RESPONSE_BYTES + 1)

    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("NBU response exceeds size limit")

    payload = json.loads(
        raw.decode("utf-8-sig"),
        parse_float=Decimal,
    )

    return parse_rates(payload)


class ExchangeRateCache:
    def __init__(self) -> None:
        self._lock = Lock()
        self._snapshot: RateSnapshot | None = None
        self._fetched_at = 0.0
        self._next_attempt = 0.0

    def _fallback(self, now: float) -> RateResult:
        if (
            self._snapshot is not None
            and now - self._fetched_at <= MAX_STALE_AGE
        ):
            return RateResult(
                status="stale",
                snapshot=self._snapshot,
            )

        return RateResult(status="unavailable")

    def get(self) -> RateResult:
        with self._lock:
            now = time.monotonic()

            if (
                self._snapshot is not None
                and now - self._fetched_at < CACHE_TTL
            ):
                return RateResult(
                    status="cached",
                    snapshot=self._snapshot,
                )

            if now < self._next_attempt:
                return self._fallback(now)

            try:
                snapshot = fetch_rates()
            except (
                OSError,
                HTTPException,
                ValueError,
                TypeError,
                KeyError,
                ArithmeticError,
            ):
                now = time.monotonic()
                self._next_attempt = now + RETRY_INTERVAL

                return self._fallback(now)

            now = time.monotonic()

            self._snapshot = snapshot
            self._fetched_at = now
            self._next_attempt = now + CACHE_TTL

            return RateResult(
                status="fresh",
                snapshot=snapshot,
            )


exchange_rate_cache = ExchangeRateCache()
