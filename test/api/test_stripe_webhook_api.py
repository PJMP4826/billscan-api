import asyncio
import json
from collections.abc import Mapping
from typing import Any

import httpx
from fastapi import FastAPI
from pytest import MonkeyPatch

import api.http.controllers.stripe_webhook_controller as webhook_module
from api.middlewares.exception_handlers.exception_handlers import (
    register_http_exception_handler,
)
from api.routes.webhooks_api_routes import router
from src.domain.errors.payment_error import (
    PaymentWebhookSignatureInvalidError,
)


class _FakeHandleStripeWebhookUseCase:
    def __init__(self, error: Exception | None = None) -> None:
        self._error = error
        self.headers: Mapping[str, str] | None = None
        self.raw_body: bytes | None = None

    async def execute(
        self, *, headers: Mapping[str, str], raw_body: bytes
    ) -> None:
        self.headers = headers
        self.raw_body = raw_body
        if self._error is not None:
            raise self._error


def _build_app(
    monkeypatch: MonkeyPatch, use_case: _FakeHandleStripeWebhookUseCase
) -> FastAPI:
    app = FastAPI()
    register_http_exception_handler(app)
    app.include_router(router)
    monkeypatch.setattr(
        webhook_module, "get_handle_stripe_webhook_use_case", lambda: use_case
    )
    return app


def _request(app: FastAPI, **kwargs: Any) -> httpx.Response:
    async def _call() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            return await client.post("/webhooks/stripe", **kwargs)

    return asyncio.run(_call())


def test_webhook_returns_received_and_passes_raw_body(
    monkeypatch: MonkeyPatch,
) -> None:
    use_case = _FakeHandleStripeWebhookUseCase()
    app = _build_app(monkeypatch, use_case)
    payload = {"id": "evt_1", "type": "payment_intent.succeeded"}
    raw = json.dumps(payload, separators=(",", ":")).encode()

    response = _request(
        app,
        content=raw,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": "t=1,v1=firma",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"received": True}
    assert use_case.raw_body == raw
    assert use_case.headers is not None
    assert use_case.headers["stripe-signature"] == "t=1,v1=firma"


def test_webhook_invalid_signature_returns_400(
    monkeypatch: MonkeyPatch,
) -> None:
    use_case = _FakeHandleStripeWebhookUseCase(
        error=PaymentWebhookSignatureInvalidError()
    )
    app = _build_app(monkeypatch, use_case)

    response = _request(
        app,
        content=b"{}",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert (
        response.json()["error_code"]
        == "PAYMENT_WEBHOOK_SIGNATURE_INVALID"
    )
