import asyncio
from typing import Any

import httpx
from fastapi import FastAPI
from pytest import MonkeyPatch

import api.http.controllers.list_plans_controller as list_plans_module
from api.middlewares.exception_handlers.exception_handlers import (
    register_http_exception_handler,
)
from api.routes.http_api_routes import router
from src.application.dtos.plan_dto import PlanDto, PlanPriceDto
from src.domain.errors.plan_error import PlanCatalogError


class _FakeListPlansUseCase:
    def __init__(
        self,
        plans: list[PlanDto] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._plans = plans or []
        self._error = error

    async def execute(self) -> list[PlanDto]:
        if self._error is not None:
            raise self._error
        return self._plans


def _plans() -> list[PlanDto]:
    return [
        PlanDto(
            code="free",
            name="Prueba gratis",
            description="Para probar la facturación.",
            periodicity="LIFETIME",
            price=None,
            invoices_limit=3,
            is_purchasable=False,
            features=["1 RFC incluido"],
        ),
        PlanDto(
            code="emprendedor",
            name="Emprendedor",
            description="Para empezar.",
            periodicity="MONTHLY",
            price=PlanPriceDto(9_900, "mxn", "99.00"),
            invoices_limit=10,
            is_purchasable=True,
            features=["RFCs ilimitados", "Soporte prioritario"],
        ),
        PlanDto(
            code="standard",
            name="Standard",
            description="Para negocios frecuentes.",
            periodicity="MONTHLY",
            price=PlanPriceDto(24_900, "mxn", "249.00"),
            invoices_limit=30,
            is_purchasable=True,
            features=["RFCs ilimitados", "Soporte prioritario"],
        ),
        PlanDto(
            code="pro",
            name="Pro",
            description="Para más volumen.",
            periodicity="MONTHLY",
            price=PlanPriceDto(65_900, "mxn", "659.00"),
            invoices_limit=80,
            is_purchasable=True,
            features=["RFCs ilimitados", "Soporte prioritario"],
        ),
        PlanDto(
            code="plus",
            name="Plus",
            description="Para alto volumen.",
            periodicity="MONTHLY",
            price=PlanPriceDto(164_900, "mxn", "1649.00"),
            invoices_limit=200,
            is_purchasable=True,
            features=["RFCs ilimitados", "Soporte prioritario"],
        ),
    ]


def _build_app(
    monkeypatch: MonkeyPatch, use_case: _FakeListPlansUseCase
) -> FastAPI:
    app = FastAPI()
    register_http_exception_handler(app)
    app.include_router(router)
    monkeypatch.setattr(
        list_plans_module, "get_list_plans_use_case", lambda: use_case
    )
    return app


def _request(app: FastAPI, method: str, path: str, **kwargs: Any) -> httpx.Response:
    async def _call() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(_call())


def test_list_plans_is_public_and_returns_catalog_in_canonical_order(
    monkeypatch: MonkeyPatch,
) -> None:
    app = _build_app(monkeypatch, _FakeListPlansUseCase(plans=_plans()))

    response = _request(app, "GET", "/api/plans")

    assert "authorization" not in response.request.headers
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == 200
    plans = body["data"]["plans"]
    assert [plan["code"] for plan in plans] == [
        "free",
        "emprendedor",
        "standard",
        "pro",
        "plus",
    ]
    assert plans[0] == {
        "code": "free",
        "name": "Prueba gratis",
        "description": "Para probar la facturación.",
        "periodicity": "LIFETIME",
        "price": None,
        "invoices_limit": 3,
        "is_purchasable": False,
        "features": ["1 RFC incluido"],
    }
    assert plans[2]["price"] == {
        "amount_centavos": 24_900,
        "currency": "mxn",
        "amount": "249.00",
    }
    assert plans[2]["is_purchasable"] is True
    assert plans[1]["features"] == ["RFCs ilimitados", "Soporte prioritario"]
    assert "rfcs" not in response.text


def test_list_plans_maps_catalog_error(monkeypatch: MonkeyPatch) -> None:
    app = _build_app(
        monkeypatch,
        _FakeListPlansUseCase(error=PlanCatalogError()),
    )

    response = _request(app, "GET", "/api/plans")

    assert response.status_code == 500
    assert response.json()["error_code"] == "PLAN_CATALOG_ERROR"
