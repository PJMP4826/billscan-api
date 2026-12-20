import pytest
from pydantic import BaseModel, ValidationError

from src.infrastructure.schemas.stripe_schemas import StripePaymentEventType


def test_is_a_pydantic_model():
    assert issubclass(StripePaymentEventType, BaseModel)


@pytest.mark.parametrize(
    "event_type",
    [
        "payment_intent.succeeded",
        "payment_intent.payment_failed",
        "payment_intent.canceled",
    ],
)
def test_accepts_managed_stripe_event_types(event_type: str):
    schema = StripePaymentEventType(value=event_type)

    assert schema.value == event_type


def test_from_provider_type_resolves_managed_types_without_whitespace():
    resolved = StripePaymentEventType.from_provider_type(
        " payment_intent.succeeded "
    )

    assert resolved == StripePaymentEventType(value="payment_intent.succeeded")


@pytest.mark.parametrize(
    "event_type",
    [
        None,
        "",
        "   ",
        "charge.refunded",
        "charge.dispute.created",
        "payment_intent.created",
    ],
)
def test_from_provider_type_returns_none_for_unmanaged_events(
    event_type: str | None,
):
    assert StripePaymentEventType.from_provider_type(event_type) is None


def test_rejects_unmanaged_event_type_at_construction():
    with pytest.raises(ValidationError):
        StripePaymentEventType(value="charge.refunded")  # type: ignore[arg-type]


def test_schema_is_frozen():
    schema = StripePaymentEventType(value="payment_intent.succeeded")

    with pytest.raises(ValidationError):
        schema.value = "payment_intent.canceled"  # type: ignore[misc]
