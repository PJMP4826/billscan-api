from datetime import datetime, timedelta, timezone

import pytest

from src.domain.entities.free_rfc_claim import FreeRfcClaim
from src.domain.entities.payment import Payment
from src.domain.entities.payment_event import PaymentEvent
from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_outcome import PaymentEventOutcome
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode

UTC = timezone.utc
T0 = datetime(2026, 1, 31, 18, 30, tzinfo=UTC)
PERIOD_END = datetime(2026, 2, 28, 18, 30, tzinfo=UTC)


def _pending_payment(provider: PaymentProvider = PaymentProvider.STRIPE) -> Payment:
    return Payment(
        plan_code=PlanCode.EMPRENDEDOR,
        amount_centavos=9_900,
        contracted_invoices_limit=10,
        provider=provider,
    )


def test_payment_starts_pending_and_uses_mxn():
    payment = _pending_payment()

    assert payment.status is PaymentStatus.PENDING
    assert payment.currency == "mxn"
    assert payment.contracted_invoices_limit == 10
    assert payment.provider is PaymentProvider.STRIPE
    assert payment.provider_payment_id is None
    assert payment.checkout_token is None
    assert payment.last_event_at is None
    assert payment.is_terminal is False


def test_payment_accepts_any_configured_provider():
    payment = Payment(
        plan_code=PlanCode.PRO,
        amount_centavos=65_900,
        contracted_invoices_limit=80,
        provider="google_play_billing",
    )

    assert payment.provider is PaymentProvider.GOOGLE_PLAY_BILLING


def test_payment_rejects_free_plan_or_invalid_amount():
    with pytest.raises(ValueError):
        Payment(
            plan_code=PlanCode.FREE,
            amount_centavos=9_900,
            contracted_invoices_limit=10,
            provider=PaymentProvider.STRIPE,
        )
    with pytest.raises(ValueError):
        Payment(
            plan_code=PlanCode.PRO,
            amount_centavos=0,
            contracted_invoices_limit=80,
            provider=PaymentProvider.STRIPE,
        )


def test_payment_rejects_invalid_contracted_invoices_limit():
    for invalid_limit in (0, -1, True):
        with pytest.raises(ValueError):
            Payment(
                plan_code=PlanCode.PRO,
                amount_centavos=65_900,
                contracted_invoices_limit=invalid_limit,
                provider=PaymentProvider.STRIPE,
            )


def test_payment_rejects_unsupported_currency_or_provider():
    with pytest.raises(ValueError, match="MXN"):
        Payment(
            plan_code=PlanCode.PRO,
            amount_centavos=9_900,
            contracted_invoices_limit=80,
            provider=PaymentProvider.STRIPE,
            currency="usd",
        )
    with pytest.raises(ValueError, match="Unsupported payment provider"):
        Payment(
            plan_code=PlanCode.PRO,
            amount_centavos=9_900,
            contracted_invoices_limit=80,
            provider="paypal",
        )


def test_attach_provider_payment_sets_opaque_references():
    payment = _pending_payment()

    payment.attach_provider_payment("pay_123", "checkout_opaque_token")

    assert payment.provider_payment_id == "pay_123"
    assert payment.checkout_token == "checkout_opaque_token"

    with pytest.raises(ValueError):
        payment.attach_provider_payment("   ")
    with pytest.raises(ValueError):
        payment.attach_provider_payment("pay_123", "   ")


def test_mark_succeeded_sets_terminal_state_and_period():
    payment = _pending_payment()

    applied = payment.mark_succeeded(
        period_start=T0,
        period_end=PERIOD_END,
        confirmed_at=T0,
        event_occurred_at=T0,
    )

    assert applied is True
    assert payment.status is PaymentStatus.SUCCEEDED
    assert payment.confirmed_at == T0
    assert payment.period_start == T0
    assert payment.period_end == PERIOD_END
    assert payment.last_event_at == T0
    assert payment.is_terminal is True


def test_mark_succeeded_is_idempotent_on_terminal_states():
    payment = _pending_payment()
    payment.mark_succeeded(T0, PERIOD_END, T0)

    assert payment.mark_succeeded(T0, PERIOD_END, T0) is False

    canceled = _pending_payment()
    canceled.mark_canceled(T0)
    assert canceled.mark_succeeded(T0, PERIOD_END, T0) is False

    review = _pending_payment()
    review.mark_review()
    assert review.mark_succeeded(T0, PERIOD_END, T0) is False


def test_failed_payment_can_be_confirmed_by_a_later_event():
    payment = _pending_payment()
    failed_at = T0 - timedelta(minutes=5)

    assert payment.mark_failed(failed_at) is True
    assert payment.status is PaymentStatus.FAILED
    assert payment.failed_at == failed_at

    assert payment.mark_succeeded(T0, PERIOD_END, T0) is True
    assert payment.status is PaymentStatus.SUCCEEDED


def test_canceled_payment_is_terminal():
    payment = _pending_payment()

    assert payment.mark_canceled(T0) is True
    assert payment.mark_canceled(T0) is False
    assert payment.mark_failed(T0) is False
    assert payment.status is PaymentStatus.CANCELED


def test_review_payment_does_not_activate_or_allow_recovery():
    payment = _pending_payment()

    assert payment.mark_review(event_occurred_at=T0) is True
    assert payment.status is PaymentStatus.REVIEW
    assert payment.confirmed_at is None
    assert payment.period_start is None
    assert payment.mark_succeeded(T0, PERIOD_END, T0) is False


def test_payment_event_ordering_helper():
    payment = _pending_payment()
    payment.mark_succeeded(T0, PERIOD_END, T0, event_occurred_at=T0)

    assert payment.is_event_newer(T0) is False
    assert payment.is_event_newer(T0 - timedelta(seconds=1)) is False
    assert payment.is_event_newer(T0 + timedelta(seconds=1)) is True


def test_payment_event_records_event_type_and_marks_processed():
    event = PaymentEvent(
        provider_event_id="evt_1",
        provider=PaymentProvider.STRIPE,
        event_type="payment_intent.succeeded",
        occurred_at=T0,
        environment=PaymentEnvironment.TEST,
    )
    unknown = PaymentEvent(
        provider_event_id="evt_2",
        provider=PaymentProvider.STRIPE,
        event_type="charge.refunded",
        occurred_at=T0,
        environment=PaymentEnvironment.TEST,
    )

    assert event.event_type == "payment_intent.succeeded"
    assert event.outcome is PaymentEventOutcome.RECEIVED
    assert unknown.event_type == "charge.refunded"

    event.mark_processed(T0)
    assert event.outcome is PaymentEventOutcome.PROCESSED
    assert event.processed_at == T0


def test_payment_event_accepts_any_configured_provider_and_environment():
    event = PaymentEvent(
        provider_event_id="evt_1",
        provider="google_play_billing",
        event_type="purchase.completed",
        occurred_at=T0,
        environment=PaymentEnvironment.LIVE,
    )

    assert event.provider is PaymentProvider.GOOGLE_PLAY_BILLING
    assert event.environment is PaymentEnvironment.LIVE


def test_payment_event_rejects_unknown_provider_or_environment():
    with pytest.raises(ValueError, match="payment event provider"):
        PaymentEvent(
            provider_event_id="evt_1",
            provider="paypal",
            event_type="payment.succeeded",
            occurred_at=T0,
            environment=PaymentEnvironment.TEST,
        )
    with pytest.raises(ValueError, match="payment environment"):
        PaymentEvent(
            provider_event_id="evt_1",
            provider=PaymentProvider.STRIPE,
            event_type="payment_intent.succeeded",
            occurred_at=T0,
            environment="STAGING",
        )


def test_processed_event_cannot_keep_received_outcome():
    with pytest.raises(ValueError):
        PaymentEvent(
            provider_event_id="evt_2",
            provider=PaymentProvider.STRIPE,
            event_type="payment_intent.canceled",
            occurred_at=T0,
            environment=PaymentEnvironment.TEST,
            outcome="RECEIVED",
            processed_at=T0,
        )


def test_free_rfc_claim_requires_64_char_hash_and_supports_missing_user():
    rfc_hash = "a" * 64

    claim = FreeRfcClaim(rfc_hash=rfc_hash, first_receipt_id=10)

    assert claim.user_id is None
    assert claim.rfc_hash == rfc_hash

    with pytest.raises(ValueError, match="64-character"):
        FreeRfcClaim(rfc_hash="short")
