from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.application.dtos.payment_webhook_event_dto import PaymentWebhookEventDto
from src.application.mappers.payment_webhook_mapper import PaymentWebhookMapper
from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_kind import PaymentEventKind
from src.domain.enums.payment_provider import PaymentProvider

T0 = datetime(2026, 1, 31, 18, 30, tzinfo=timezone.utc)


def test_maps_normalized_dto_to_domain_event():
    dto = PaymentWebhookEventDto(
        provider=PaymentProvider.GOOGLE_PLAY_BILLING,
        provider_event_id="evt_1",
        event_type="purchase.completed",
        kind=PaymentEventKind.PAYMENT_SUCCEEDED,
        occurred_at=T0,
        environment=PaymentEnvironment.LIVE,
        provider_payment_id="pay_1",
        payment_id=42,
        payload={"raw": True},
    )

    event = PaymentWebhookMapper.to_domain_event(dto)

    assert event.provider_event_id == "evt_1"
    assert event.provider is PaymentProvider.GOOGLE_PLAY_BILLING
    assert event.event_type == "purchase.completed"
    assert event.occurred_at == T0
    assert event.environment is PaymentEnvironment.LIVE
    assert event.payment_id == 42
    assert event.payload == {"raw": True}


def test_mapper_rejects_invalid_domain_event():
    dto = PaymentWebhookEventDto(
        provider=PaymentProvider.STRIPE,
        provider_event_id="   ",
        event_type="payment_intent.succeeded",
        kind=PaymentEventKind.PAYMENT_SUCCEEDED,
        occurred_at=T0,
        environment=PaymentEnvironment.TEST,
        payload={},
    )

    with pytest.raises(ValueError, match="provider_event_id"):
        PaymentWebhookMapper.to_domain_event(dto)
