import asyncio

import pytest

from src.application.use_cases.list_plans_use_case import ListPlansUseCase
from src.domain.errors.plan_error import PlanCatalogError
from src.domain.ports.plan_catalog_port import PlanCatalogPort
from src.infrastructure.adapters.catalog.hardcoded_plan_catalog_adapter import (
    HardcodedPlanCatalogAdapter,
)


class _FailingCatalog(PlanCatalogPort):
    async def list_offers(self):
        raise RuntimeError("catalog down")

    async def get_offer(self, code):
        raise RuntimeError("catalog down")

    async def get_default_offer(self):
        raise RuntimeError("catalog down")


class _EmptyCatalog(PlanCatalogPort):
    async def list_offers(self):
        return ()

    async def get_offer(self, code):
        raise ValueError("missing")

    async def get_default_offer(self):
        raise ValueError("missing")


def test_list_plans_returns_five_plans_in_canonical_order() -> None:
    use_case = ListPlansUseCase(plan_catalog=HardcodedPlanCatalogAdapter())

    plans = asyncio.run(use_case.execute())

    assert [plan.code for plan in plans] == [
        "free",
        "emprendedor",
        "standard",
        "pro",
        "plus",
    ]
    assert plans[0].price is None
    assert plans[0].is_purchasable is False
    assert plans[0].description == "Para probar la facturación de tus primeros tickets."
    assert plans[0].features[:2] == ["1 RFC para facturar", "3 facturas gratis"]
    assert plans[1].price is not None
    assert plans[1].description == "Ideal para empezar a automatizar tu facturación."
    assert plans[1].features[:2] == [
        "RFCs ilimitados (uno activo a la vez)",
        "Soporte prioritario",
    ]
    assert plans[1].price.amount == "99.00"
    assert plans[1].price.currency == "mxn"
    assert plans[1].is_purchasable is True


def test_list_plans_maps_catalog_failure() -> None:
    use_case = ListPlansUseCase(plan_catalog=_FailingCatalog())

    with pytest.raises(PlanCatalogError):
        asyncio.run(use_case.execute())


def test_list_plans_rejects_empty_catalog() -> None:
    use_case = ListPlansUseCase(plan_catalog=_EmptyCatalog())

    with pytest.raises(PlanCatalogError):
        asyncio.run(use_case.execute())
