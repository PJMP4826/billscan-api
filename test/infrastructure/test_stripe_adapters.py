import asyncio
import json
import time
from types import SimpleNamespace
from typing import Any

import pytest
import stripe
from stripe._webhook import WebhookSignature

from src.application.dtos.provider_payment_request_dto import (
    ProviderPaymentRequestDto,
)
from src.domain.enums.payment_event_kind import PaymentEventKind
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.provider_payment_state import ProviderPaymentState
from src.domain.errors.payment_error import PaymentProviderError
from src.infrastructure.adapters.payment_providers.stripe.stripe_gateway import (
    StripeGateway,
)
from src.infrastructure.adapters.payment_providers.stripe.stripe_webhook_handler import (
    StripeWebhookHandler,
)

_WEBHOOK_SECRET = "whsec_test_secret"


def _request() -> ProviderPaymentRequestDto:
    return ProviderPaymentRequestDto(
        payment_id=1,
        user_id="user_123",
        plan_code=PlanCode.EMPRENDEDOR,
        amount_centavos=9_900,
        currency="mxn",
        idempotency_key="billscan-checkout-test",
        metadata={
            "payment_id": "1",
            "user_id": "user_123",
            "plan_code": "emprendedor",
        },
    )


class _FakePaymentIntents:
    def __init__(
        self, outcome: object, retrieve_outcome: object | None = None
    ) -> None:
        self.outcome = outcome
        self.retrieve_outcome = (
            outcome if retrieve_outcome is None else retrieve_outcome
        )
        self.calls: list[tuple[dict[str, Any], dict[str, Any]]] = []
        self.retrieve_calls: list[str] = []

    async def create_async(
        self, params: dict[str, Any], options: dict[str, Any] | None = None
    ) -> object:
        self.calls.append((params, options or {}))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    async def retrieve_async(self, intent: str) -> object:
        self.retrieve_calls.append(intent)
        if isinstance(self.retrieve_outcome, Exception):
            raise self.retrieve_outcome
        return self.retrieve_outcome


def _gateway(
    outcome: object,
    monkeypatch: pytest.MonkeyPatch,
    *,
    retrieve_outcome: object | None = None,
) -> tuple[StripeGateway, _FakePaymentIntents]:
    payment_intents = _FakePaymentIntents(outcome, retrieve_outcome)
    client = SimpleNamespace(
        v1=SimpleNamespace(payment_intents=payment_intents)
    )
    monkeypatch.setattr(stripe, "StripeClient", lambda *args, **kwargs: client)
    return StripeGateway(secret_key="sk_test_secret"), payment_intents


def test_gateway_creates_payment_intent_with_idempotency_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, payment_intents = _gateway(
        SimpleNamespace(id="pi_test_123", client_secret="pi_test_123_secret_abc"),
        monkeypatch,
    )

    session = asyncio.run(gateway.create_payment(_request()))

    assert session.provider_payment_id == "pi_test_123"
    assert session.checkout_token == "pi_test_123_secret_abc"
    params, options = payment_intents.calls[0]
    assert params["amount"] == 9_900
    assert params["currency"] == "mxn"
    assert params["metadata"]["payment_id"] == "1"
    assert options == {"idempotency_key": "billscan-checkout-test"}


@pytest.mark.parametrize(
    ("stripe_status", "expected_state"),
    [
        ("succeeded", ProviderPaymentState.SUCCEEDED),
        ("canceled", ProviderPaymentState.CANCELED),
        ("processing", ProviderPaymentState.IN_PROGRESS),
        ("requires_action", ProviderPaymentState.IN_PROGRESS),
    ],
)
def test_gateway_retrieves_and_maps_payment_intent_status(
    monkeypatch: pytest.MonkeyPatch,
    stripe_status: str,
    expected_state: ProviderPaymentState,
) -> None:
    gateway, payment_intents = _gateway(
        SimpleNamespace(id="pi_create", client_secret="secret_create"),
        monkeypatch,
        retrieve_outcome=SimpleNamespace(
            id="pi_test_123",
            status=stripe_status,
            amount=9_900,
            currency="mxn",
            client_secret="secret_should_not_be_exposed",
        ),
    )

    status = asyncio.run(gateway.retrieve_payment("pi_test_123"))

    assert status.provider is PaymentProvider.STRIPE
    assert status.provider_payment_id == "pi_test_123"
    assert status.state is expected_state
    assert status.amount_centavos == 9_900
    assert status.currency == "mxn"
    assert not hasattr(status, "checkout_token")
    assert payment_intents.retrieve_calls == ["pi_test_123"]


def test_gateway_rejects_unknown_retrieved_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _ = _gateway(
        SimpleNamespace(id="pi_create", client_secret="secret_create"),
        monkeypatch,
        retrieve_outcome=SimpleNamespace(
            id="pi_test_123",
            status="some_new_status",
            amount=9_900,
            currency="mxn",
        ),
    )

    with pytest.raises(PaymentProviderError):
        asyncio.run(gateway.retrieve_payment("pi_test_123"))


def test_gateway_classifies_retrieve_error_as_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _ = _gateway(
        SimpleNamespace(id="pi_create", client_secret="secret_create"),
        monkeypatch,
        retrieve_outcome=stripe.APIConnectionError("Network error."),
    )

    with pytest.raises(PaymentProviderError):
        asyncio.run(gateway.retrieve_payment("pi_test_123"))


def test_gateway_classifies_invalid_request_as_definitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _ = _gateway(
        stripe.InvalidRequestError(
            "Invalid amount.", param="amount", code="parameter_invalid"
        ),
        monkeypatch,
    )

    with pytest.raises(PaymentProviderError):
        asyncio.run(gateway.create_payment(_request()))


def test_gateway_classifies_connection_error_as_ambiguous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _ = _gateway(
        stripe.APIConnectionError("Network error."), monkeypatch
    )

    with pytest.raises(PaymentProviderError):
        asyncio.run(gateway.create_payment(_request()))


def _signed_fixture() -> tuple[bytes, str]:
    timestamp = int(time.time())
    payload = {
        "id": "evt_test_succeeded_1",
        "type": "payment_intent.succeeded",
        "created": timestamp,
        "livemode": False,
        "data": {
            "object": {
                "id": "pi_test_123",
                "amount": 9_900,
                "currency": "mxn",
                "metadata": {"payment_id": "1"},
            }
        },
    }
    raw = json.dumps(payload, separators=(",", ":"))
    signature = WebhookSignature.generate_signature_header(
        raw, _WEBHOOK_SECRET, timestamp
    )
    return raw.encode(), signature


def test_webhook_handler_verifies_signature_and_parses_fixture() -> None:
    handler = StripeWebhookHandler(webhook_secret=_WEBHOOK_SECRET)
    raw_body, signature = _signed_fixture()

    valid = asyncio.run(
        handler.verify_signature({"Stripe-Signature": signature}, raw_body)
    )
    dto = asyncio.run(handler.parse_event(raw_body))

    assert valid is True
    assert dto.provider_event_id == "evt_test_succeeded_1"
    assert dto.kind is PaymentEventKind.PAYMENT_SUCCEEDED
    assert dto.provider_payment_id == "pi_test_123"
    assert dto.payment_id == 1
    assert dto.amount_centavos == 9_900
    assert dto.payload["data"]["object"]["id"] == "pi_test_123"


def test_webhook_handler_rejects_tampered_body() -> None:
    handler = StripeWebhookHandler(webhook_secret=_WEBHOOK_SECRET)
    raw_body, signature = _signed_fixture()
    tampered = raw_body.replace(b"9900", b"100")

    valid = asyncio.run(
        handler.verify_signature({"Stripe-Signature": signature}, tampered)
    )

    assert valid is False
