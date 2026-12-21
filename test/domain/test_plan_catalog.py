import asyncio
from dataclasses import fields

import pytest

from src.domain.enums.plan_code import PlanCode
from src.domain.enums.plan_periodicity import PlanPeriodicity
from src.domain.services.catalog_invariants import validate_catalog
from src.domain.value_objects.limit_value import LimitValue
from src.domain.value_objects.plan import Plan
from src.domain.value_objects.plan_offer import PlanOffer
from src.domain.value_objects.price import Price
from src.infrastructure.adapters.catalog.hardcoded_plan_catalog_adapter import (
    HardcodedPlanCatalogAdapter,
)
from src.infrastructure.catalog.plan_catalog_data import (
    COMMON_FEATURES,
    FREE_FEATURES,
    PAID_FEATURES,
    PLAN_OFFERS,
)

EXPECTED_CATALOG = [
    (PlanCode.FREE, "Prueba gratis", PlanPeriodicity.LIFETIME, 3, None),
    (PlanCode.EMPRENDEDOR, "Emprendedor", PlanPeriodicity.MONTHLY, 10, 9_900),
    (PlanCode.STANDARD, "Standard", PlanPeriodicity.MONTHLY, 30, 24_900),
    (PlanCode.PRO, "Pro", PlanPeriodicity.MONTHLY, 80, 65_900),
    (PlanCode.PLUS, "Plus", PlanPeriodicity.MONTHLY, 200, 164_900),
]


@pytest.fixture
def adapter() -> HardcodedPlanCatalogAdapter:
    return HardcodedPlanCatalogAdapter()


def test_catalog_has_five_plans_in_canonical_order(
    adapter: HardcodedPlanCatalogAdapter,
):
    offers = asyncio.run(adapter.list_offers())

    assert [offer.code for offer in offers] == [row[0] for row in EXPECTED_CATALOG]


@pytest.mark.parametrize(
    ("code", "name", "periodicity", "limit", "amount_centavos"),
    EXPECTED_CATALOG,
)
def test_catalog_values_match_agreed_offer(
    adapter: HardcodedPlanCatalogAdapter,
    code: PlanCode,
    name: str,
    periodicity: PlanPeriodicity,
    limit: int,
    amount_centavos: int | None,
):
    offer = asyncio.run(adapter.get_offer(code))

    assert offer.name == name
    assert offer.periodicity is periodicity
    assert offer.invoices_limit == limit
    if amount_centavos is None:
        assert offer.price is None
    else:
        assert offer.price is not None
        assert offer.price.amount_centavos == amount_centavos
        assert offer.price.currency == "mxn"


def test_free_offer_is_not_purchasable_and_paid_offers_are(
    adapter: HardcodedPlanCatalogAdapter,
):
    offers = asyncio.run(adapter.list_offers())
    free = next(offer for offer in offers if offer.code is PlanCode.FREE)

    assert free.is_paid is False
    assert free.is_purchasable is False
    assert free.price is None
    for offer in offers:
        if offer.code is PlanCode.FREE:
            continue
        assert offer.is_paid is True
        assert offer.is_purchasable is True
        assert offer.price is not None


def test_get_offer_accepts_string_code(adapter: HardcodedPlanCatalogAdapter):
    offer = asyncio.run(adapter.get_offer("standard"))

    assert offer.code is PlanCode.STANDARD


def test_get_offer_rejects_unknown_code(adapter: HardcodedPlanCatalogAdapter):
    with pytest.raises(ValueError, match="Unknown plan code"):
        asyncio.run(adapter.get_offer("enterprise"))


def test_default_offer_is_free(adapter: HardcodedPlanCatalogAdapter):
    offer = asyncio.run(adapter.get_default_offer())

    assert offer.code is PlanCode.FREE


def test_adapter_orders_offers_deterministically(adapter: HardcodedPlanCatalogAdapter):
    reversed_adapter = HardcodedPlanCatalogAdapter(tuple(reversed(PLAN_OFFERS)))

    offers = asyncio.run(reversed_adapter.list_offers())

    assert [offer.code for offer in offers] == [row[0] for row in EXPECTED_CATALOG]


def test_rejects_empty_catalog():
    with pytest.raises(ValueError, match="must not be empty"):
        validate_catalog(())


def test_adapter_fails_on_construction_when_a_plan_is_missing():
    incomplete = tuple(
        offer for offer in PLAN_OFFERS if offer.code is not PlanCode.STANDARD
    )

    with pytest.raises(ValueError, match="Missing plans in catalog: standard"):
        HardcodedPlanCatalogAdapter(incomplete)


def test_adapter_fails_on_construction_with_duplicate_plan():
    duplicated = PLAN_OFFERS + (PLAN_OFFERS[0],)

    with pytest.raises(ValueError, match="Duplicate plan code: 'free'"):
        HardcodedPlanCatalogAdapter(duplicated)


def test_free_offer_rejects_price():
    paid_plan = Plan(
        code=PlanCode.EMPRENDEDOR,
        name="Emprendedor",
        periodicity=PlanPeriodicity.MONTHLY,
        limit=LimitValue(10),
    )
    free_plan = PLAN_OFFERS[0].plan

    with pytest.raises(ValueError, match="must not have a price"):
        PlanOffer(
            plan=free_plan,
            description="Plan gratuito",
            price=Price(9_900),
        )
    with pytest.raises(ValueError, match="must have a price"):
        PlanOffer(
            plan=paid_plan,
            description="Plan de pago",
            price=None,
        )


def test_plan_offer_requires_non_empty_description():
    with pytest.raises(ValueError, match="description must not be empty"):
        PlanOffer(
            plan=PLAN_OFFERS[0].plan,
            description=" ",
        )


def test_catalog_assigns_common_features_and_plan_specific_features():
    assert PLAN_OFFERS[0].features == FREE_FEATURES
    assert FREE_FEATURES[-len(COMMON_FEATURES):] == COMMON_FEATURES
    assert all(offer.features == PAID_FEATURES for offer in PLAN_OFFERS[1:])
    assert "Respuesta de facturación en minutos" in COMMON_FEATURES


def test_catalog_has_a_description_for_each_plan():
    assert [offer.description for offer in PLAN_OFFERS] == [
        "Para probar la facturación de tus primeros tickets.",
        "Ideal para empezar a automatizar tu facturación.",
        "Para negocios con facturación frecuente.",
        "Para negocios que necesitan facturar más cada mes.",
        "Para operaciones con un alto volumen de facturas.",
    ]


@pytest.mark.parametrize(
    ("code", "periodicity"),
    [
        (PlanCode.FREE, PlanPeriodicity.MONTHLY),
        (PlanCode.EMPRENDEDOR, PlanPeriodicity.LIFETIME),
        (PlanCode.PLUS, PlanPeriodicity.LIFETIME),
    ],
)
def test_plan_rejects_inconsistent_code_and_periodicity(
    code: PlanCode, periodicity: PlanPeriodicity
):
    with pytest.raises(ValueError):
        Plan(
            code=code,
            name="Invalido",
            periodicity=periodicity,
            limit=LimitValue(3),
        )


def test_plan_model_does_not_expose_features_or_rfcs():
    plan_fields = {item.name for item in fields(Plan)}
    offer_fields = {item.name for item in fields(PlanOffer)}

    assert "features" not in plan_fields
    assert "rfcs" not in plan_fields
    assert "features" in offer_fields
    assert "rfcs" not in offer_fields
