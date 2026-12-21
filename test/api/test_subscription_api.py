import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI
from pytest import MonkeyPatch

import api.http.controllers.get_subscription_controller as subscription_module
from api.http.dependencies import get_current_user_id
from api.middlewares.exception_handlers.exception_handlers import (
    register_http_exception_handler,
)
from api.routes.http_api_routes import router
from src.application.dtos.subscription_dto import (
    InvoiceQuotaUsageDto,
    SubscriptionDetailsDto,
    SubscriptionDto,
    SubscriptionLimitsDto,
    SubscriptionPlanDto,
)
from src.domain.errors.subscription_error import SubscriptionReadError
from src.domain.value_objects.user_id import UserId


class _FakeGetSubscriptionUseCase:
    def __init__(
        self,
        result: SubscriptionDto | None = None,
        error: Exception | None = None,
    ) -> None:
        self._result = result
        self._error = error
        self.calls: list[str] = []

    async def execute(self, user_id: UserId) -> SubscriptionDto:
        self.calls.append(user_id.value)
        if self._error is not None:
            raise self._error
        assert self._result is not None
        return self._result


def _build_app(
    monkeypatch: MonkeyPatch, use_case: _FakeGetSubscriptionUseCase
) -> FastAPI:
    app = FastAPI()
    register_http_exception_handler(app)
    app.include_router(router)
    app.dependency_overrides[get_current_user_id] = lambda: UserId("user_123")
    monkeypatch.setattr(
        subscription_module,
        "get_get_subscription_use_case",
        lambda: use_case,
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


def test_get_subscription_for_free_returns_null_dates_and_catalog_limit(
    monkeypatch: MonkeyPatch,
) -> None:
    use_case = _FakeGetSubscriptionUseCase(
        result=SubscriptionDto(
            plan=SubscriptionPlanDto(
                code="free",
                name="Prueba gratis",
                periodicity="LIFETIME",
            ),
            subscription=SubscriptionDetailsDto(
                status="ACTIVE",
                plan_code="free",
                current_period_start=None,
                current_period_end=None,
            ),
            limits=SubscriptionLimitsDto(
                invoices_per_period=InvoiceQuotaUsageDto(
                    limit=3, used=1, remaining=2
                )
            ),
        )
    )
    app = _build_app(monkeypatch, use_case)

    response = _request(app, "GET", "/api/subscription")

    assert response.status_code == 200
    assert response.json() == {
        "status": 200,
        "data": {
            "plan": {
                "code": "free",
                "name": "Prueba gratis",
                "periodicity": "LIFETIME",
            },
            "subscription": {
                "status": "ACTIVE",
                "plan_code": "free",
                "current_period_start": None,
                "current_period_end": None,
            },
            "limits": {
                "invoices_per_period": {
                    "limit": 3,
                    "used": 1,
                    "remaining": 2,
                }
            },
        },
    }
    assert "rfcs" not in response.text
    assert "features" not in response.text
    assert use_case.calls == ["user_123"]


def test_get_subscription_for_active_paid_returns_period_and_limits(
    monkeypatch: MonkeyPatch,
) -> None:
    start = datetime(2026, 12, 17, 18, 30, tzinfo=timezone.utc)
    end = datetime(2027, 1, 17, 18, 30, tzinfo=timezone.utc)
    use_case = _FakeGetSubscriptionUseCase(
        result=SubscriptionDto(
            plan=SubscriptionPlanDto(
                code="standard",
                name="Standard",
                periodicity="MONTHLY",
            ),
            subscription=SubscriptionDetailsDto(
                status="ACTIVE",
                plan_code="standard",
                current_period_start=start,
                current_period_end=end,
            ),
            limits=SubscriptionLimitsDto(
                invoices_per_period=InvoiceQuotaUsageDto(
                    limit=42, used=4, remaining=38
                )
            ),
        )
    )
    app = _build_app(monkeypatch, use_case)

    response = _request(app, "GET", "/api/subscription")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["plan"]["code"] == "standard"
    assert data["subscription"] == {
        "status": "ACTIVE",
        "plan_code": "standard",
        "current_period_start": "2026-12-17T18:30:00+00:00",
        "current_period_end": "2027-01-17T18:30:00+00:00",
    }
    assert data["limits"] == {
        "invoices_per_period": {
            "limit": 42,
            "used": 4,
            "remaining": 38,
        }
    }


def test_get_subscription_for_expired_returns_no_plan_and_empty_limits(
    monkeypatch: MonkeyPatch,
) -> None:
    start = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
    end = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    use_case = _FakeGetSubscriptionUseCase(
        result=SubscriptionDto(
            plan=None,
            subscription=SubscriptionDetailsDto(
                status="EXPIRED",
                plan_code="pro",
                current_period_start=start,
                current_period_end=end,
            ),
            limits=SubscriptionLimitsDto(invoices_per_period=None),
        )
    )
    app = _build_app(monkeypatch, use_case)

    response = _request(app, "GET", "/api/subscription")

    assert response.status_code == 200
    assert response.json() == {
        "status": 200,
        "data": {
            "plan": None,
            "subscription": {
                "status": "EXPIRED",
                "plan_code": "pro",
                "current_period_start": "2026-11-01T12:00:00+00:00",
                "current_period_end": "2026-12-01T12:00:00+00:00",
            },
            "limits": {},
        },
    }


def test_get_subscription_maps_read_error(monkeypatch: MonkeyPatch) -> None:
    app = _build_app(
        monkeypatch,
        _FakeGetSubscriptionUseCase(error=SubscriptionReadError()),
    )

    response = _request(app, "GET", "/api/subscription")

    assert response.status_code == 500
    assert response.json()["error_code"] == "SUBSCRIPTION_READ_ERROR"
