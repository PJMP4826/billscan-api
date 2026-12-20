from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_kind import PaymentEventKind
from src.domain.enums.payment_provider import PaymentProvider
from src.infrastructure.mappers.stripe_webhook_mapper import StripeWebhookMapper
from src.infrastructure.schemas.stripe_schemas import (
    StripePaymentEventType,
    StripeWebhookEvent,
)

T0 = datetime(2026, 1, 31, 18, 30, tzinfo=timezone.utc)


def _stripe_event(
    event_type: str = "payment_intent.succeeded",
    *,
    livemode: bool = False,
    payload_object: dict | None = None,
) -> StripeWebhookEvent:
    return StripeWebhookEvent.model_validate(
        {
            "id": "evt_123",
            "type": event_type,
            "created": 1769884200,
            "livemode": livemode,
            "data": {
                "object": payload_object
                if payload_object is not None
                else {
                    "id": "pi_123",
                    "amount": 9900,
                    "currency": "mxn",
                    "metadata": {"payment_id": "42"},
                }
            },
        }
    )


@pytest.mark.parametrize(
    ("event_type", "expected"),
    [
        ("payment_intent.succeeded", PaymentEventKind.PAYMENT_SUCCEEDED),
        ("payment_intent.payment_failed", PaymentEventKind.PAYMENT_FAILED),
        ("payment_intent.canceled", PaymentEventKind.PAYMENT_CANCELED),
        ("charge.refunded", PaymentEventKind.UNKNOWN),
        ("charge.dispute.created", PaymentEventKind.UNKNOWN),
        ("payment_intent.created", PaymentEventKind.UNKNOWN),
        ("", PaymentEventKind.UNKNOWN),
        (None, PaymentEventKind.UNKNOWN),
    ],
)
def test_maps_stripe_event_types_to_domain_kinds(
    event_type: str | None, expected: PaymentEventKind
):
    assert StripeWebhookMapper.to_event_kind(event_type) is expected


def test_accepts_stripe_payment_event_type_schema():
    schema = StripePaymentEventType.from_provider_type("payment_intent.succeeded")

    assert (
        StripeWebhookMapper.to_event_kind(schema)
        is PaymentEventKind.PAYMENT_SUCCEEDED
    )


def test_maps_succeeded_event_to_normalized_dto():
    dto = StripeWebhookMapper.to_webhook_event(_stripe_event())

    assert dto.provider is PaymentProvider.STRIPE
    assert dto.provider_event_id == "evt_123"
    assert dto.event_type == "payment_intent.succeeded"
    assert dto.kind is PaymentEventKind.PAYMENT_SUCCEEDED
    assert dto.occurred_at == T0
    assert dto.environment is PaymentEnvironment.TEST
    assert dto.provider_payment_id == "pi_123"
    assert dto.payment_id == 42
    assert dto.confirmed_at == T0
    assert dto.amount_centavos == 9900
    assert dto.currency == "mxn"
    assert dto.failure_code is None
    assert dto.failure_message is None
    assert dto.payload["id"] == "evt_123"


def test_maps_livemode_to_live_environment():
    dto = StripeWebhookMapper.to_webhook_event(_stripe_event(livemode=True))

    assert dto.environment is PaymentEnvironment.LIVE


def test_maps_failed_event_with_sanitized_error():
    event = _stripe_event(
        "payment_intent.payment_failed",
        payload_object={
            "id": "pi_123",
            "amount": 9900,
            "currency": "MXN",
            "metadata": {"payment_id": "42"},
            "last_payment_error": {
                "code": "card_declined",
                "message": "  Your card was\n declined.  ",
            },
        },
    )

    dto = StripeWebhookMapper.to_webhook_event(event)

    assert dto.kind is PaymentEventKind.PAYMENT_FAILED
    assert dto.confirmed_at is None
    assert dto.failure_code == "card_declined"
    assert dto.failure_message == "Your card was declined."
    assert dto.currency == "mxn"


def test_unknown_event_does_not_extract_payment_references():
    event = _stripe_event(
        "charge.refunded",
        payload_object={"id": "ch_123", "amount": 9900, "currency": "mxn"},
    )

    dto = StripeWebhookMapper.to_webhook_event(event)

    assert dto.kind is PaymentEventKind.UNKNOWN
    assert dto.provider_payment_id is None
    assert dto.payment_id is None
    assert dto.confirmed_at is None
    assert dto.amount_centavos is None
    assert dto.currency is None


def test_invalid_payment_id_hint_is_ignored():
    event = _stripe_event(
        payload_object={
            "id": "pi_123",
            "metadata": {"payment_id": "not-a-number"},
        }
    )

    dto = StripeWebhookMapper.to_webhook_event(event)

    assert dto.payment_id is None


def test_schema_rejects_incomplete_event_payload():
    with pytest.raises(ValidationError):
        StripeWebhookEvent.model_validate(
            {
                "id": "evt_123",
                "type": "payment_intent.succeeded",
                "created": 1769884200,
                "data": {"object": {}},
            }
        )
