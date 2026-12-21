import asyncio
from typing import Any

import httpx
from fastapi import FastAPI
from pytest import MonkeyPatch

import api.http.controllers.create_checkout_controller as checkout_module
from api.http.dependencies import get_current_user_id
from api.middlewares.exception_handlers.exception_handlers import (
    register_http_exception_handler,
)
from api.routes.http_api_routes import router
from src.application.dtos.payment_checkout_dto import PaymentCheckoutDto
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode
from src.domain.errors.payment_error import PaymentReviewInProgressError
from src.domain.value_objects.user_id import UserId


class _FakeCreateCheckoutUseCase:
    def __init__(
        self,
        result: PaymentCheckoutDto | None = None,
        error: Exception | None = None,
    ) -> None:
        self._result = result
        self._error = error
        self.calls: list[tuple[str, str]] = []

    async def execute(
        self, user_id: UserId, plan_code: str
    ) -> PaymentCheckoutDto:
        self.calls.append((user_id.value, plan_code))
        if self._error is not None:
            raise self._error
        assert self._result is not None
        return self._result


def _build_app(
    monkeypatch: MonkeyPatch, use_case: _FakeCreateCheckoutUseCase
) -> FastAPI:
    app = FastAPI()
    register_http_exception_handler(app)
    app.include_router(router)
    app.dependency_overrides[get_current_user_id] = lambda: UserId("user_123")
    monkeypatch.setattr(
        checkout_module, "get_create_checkout_use_case", lambda: use_case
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


def test_checkout_returns_201_with_checkout_token(
    monkeypatch: MonkeyPatch,
) -> None:
    use_case = _FakeCreateCheckoutUseCase(
        result=PaymentCheckoutDto(
            payment_id=42,
            plan_code=PlanCode.EMPRENDEDOR,
            amount_centavos=9_900,
            currency="mxn",
            status=PaymentStatus.PENDING,
            provider_payment_id="pi_test_123",
            checkout_token="pi_test_123_secret_abc",
        )
    )
    app = _build_app(monkeypatch, use_case)

    response = _request(
        app,
        "POST",
        "/api/payments/checkout",
        json={"plan_code": "emprendedor"},
    )

    assert response.status_code == 201
    assert response.json() == {
        "status": 201,
        "data": {
            "payment_id": 42,
            "plan_code": "emprendedor",
            "amount_centavos": 9_900,
            "currency": "mxn",
            "status": "PENDING",
            "provider_payment_id": "pi_test_123",
            "checkout_token": "pi_test_123_secret_abc",
        },
    }
    assert use_case.calls == [("user_123", "emprendedor")]


def test_checkout_rejects_client_supplied_amount(
    monkeypatch: MonkeyPatch,
) -> None:
    use_case = _FakeCreateCheckoutUseCase()
    app = _build_app(monkeypatch, use_case)

    response = _request(
        app,
        "POST",
        "/api/payments/checkout",
        json={"plan_code": "emprendedor", "amount_centavos": 100},
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "VALIDATION_ERROR"
    assert use_case.calls == []


def test_checkout_review_returns_409(monkeypatch: MonkeyPatch) -> None:
    use_case = _FakeCreateCheckoutUseCase(
        error=PaymentReviewInProgressError()
    )
    app = _build_app(monkeypatch, use_case)

    response = _request(
        app,
        "POST",
        "/api/payments/checkout",
        json={"plan_code": "standard"},
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "PAYMENT_REVIEW_IN_PROGRESS"
