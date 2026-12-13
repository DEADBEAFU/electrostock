"""Assembly feasibility and cost analysis without stock mutation."""

from decimal import Decimal, ROUND_HALF_UP, localcontext
from pathlib import Path

from app.analysis_schemas import (
    AssemblyAnalysisResponse,
    AssemblyItemResponse,
    ExchangeRateResponse,
)
from app.services import projects
from app.services.exchange_rates import (
    RateResult,
    exchange_rate_cache,
)

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def calculate_cost(
    unit_price_minor: int,
    quantity: int,
    currency: str,
    rates: RateResult,
) -> Decimal | None:
    if unit_price_minor == 0 or quantity == 0:
        return ZERO

    if currency == "UAH":
        rate = Decimal("1")
    elif rates.snapshot is not None:
        rate = rates.snapshot.get_rate(currency)
    else:
        return None

    with localcontext() as context:
        context.prec = 40

        amount = (
            Decimal(unit_price_minor)
            * quantity
            * rate
            / 100
        )

        return amount.quantize(
            CENT,
            rounding=ROUND_HALF_UP,
        )


def sum_costs(
    amounts: list[Decimal | None],
) -> Decimal | None:
    total = ZERO

    with localcontext() as context:
        context.prec = 40

        for amount in amounts:
            if amount is None:
                return None

            total += amount

    return total


def rate_response(
    rates: RateResult,
) -> ExchangeRateResponse:
    snapshot = rates.snapshot

    if snapshot is None:
        return ExchangeRateResponse(
            status=rates.status,
        )

    return ExchangeRateResponse(
        status=rates.status,
        exchange_date=snapshot.exchange_date,
        fetched_at=snapshot.fetched_at,
        usd_uah=snapshot.usd_uah,
        eur_uah=snapshot.eur_uah,
    )


def analyze_project(
    db_path: Path,
    project_id: int,
    target_quantity: int,
) -> AssemblyAnalysisResponse | None:
    project = projects.get_project(
        db_path,
        project_id,
    )

    if project is None:
        return None

    requires_exchange = any(
        item.component.currency != "UAH"
        and item.component.unit_price_minor > 0
        for item in project.bom
    )

    if requires_exchange:
        rates = exchange_rate_cache.get()
    else:
        rates = RateResult(status="not_required")

    items: list[AssemblyItemResponse] = []

    for item in project.bom:
        component = item.component

        required = (
            item.required_quantity
            * target_quantity
        )

        deficit = max(
            0,
            required - component.quantity,
        )

        maximum = (
            component.quantity
            // item.required_quantity
        )

        total_cost = calculate_cost(
            component.unit_price_minor,
            required,
            component.currency,
            rates,
        )

        purchase_cost = calculate_cost(
            component.unit_price_minor,
            deficit,
            component.currency,
            rates,
        )

        items.append(
            AssemblyItemResponse(
                component_id=component.id,
                name=component.name,
                required_per_device=item.required_quantity,
                stock_quantity=component.quantity,
                required_quantity=required,
                deficit_quantity=deficit,
                maximum_devices=maximum,
                unit_price_minor=component.unit_price_minor,
                currency=component.currency,
                total_cost_uah=total_cost,
                purchase_cost_uah=purchase_cost,
            )
        )

    maximum_devices = min(
        (item.maximum_devices for item in items),
        default=0,
    )

    shortage_count = sum(
        item.deficit_quantity > 0
        for item in items
    )

    return AssemblyAnalysisResponse(
        project_id=project.id,
        project_name=project.name,
        target_quantity=target_quantity,
        bom_empty=not items,
        can_fulfill=(
            bool(items)
            and maximum_devices >= target_quantity
        ),
        maximum_devices=maximum_devices,
        total_component_types=len(items),
        shortage_component_types=shortage_count,
        total_cost_uah=sum_costs(
            [item.total_cost_uah for item in items]
        ),
        purchase_cost_uah=sum_costs(
            [item.purchase_cost_uah for item in items]
        ),
        exchange_rates=rate_response(rates),
        items=items,
    )
