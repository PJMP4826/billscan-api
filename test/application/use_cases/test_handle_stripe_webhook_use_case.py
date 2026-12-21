import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from src.application.dtos.payment_webhook_event_dto import (
    PaymentWebhookEventDto,
)
from src.application.use_cases.handle_stripe_webhook_use_case import (
    HandleStripeWebhookUseCase,
)
from src.domain.entities.payment import Payment
from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_kind import PaymentEventKind
from src.domain.enums.payment_event_outcome import PaymentEventOutcome
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode
from src.domain.errors.payment_error import (
    PaymentWebhookSignatureInvalidError,
)
from src.domain.services.period_calculator import PeriodCalculator
from phase4_fakes import (
    FakeUnitOfWork,
    FakeWebhookHandler,
    Phase4State,
)

_USER_ID = "user_123"
_T0 = datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc)


def _state_with_payment(**overrides: object) -> tuple[Phase4State, Payment]:
    state = Phase4State()
    values: dict[str, object] = {
        "user_id": _USER_ID,
        "plan_code": PlanCode.EMPRENDEDOR,
        "amount_centavos": 9_900,
        # Distinto del catálogo (10): debe mandar el snapshot del pago.
        "contracted_invoices_limit": 7,
        "provider": PaymentProvider.STRIPE,
        "status": PaymentStatus.PENDING,
        "provider_payment_id": "pi_test_123",
        "checkout_token": "pi_test_123_secret_abc",
    }
    values.update(overrides)
    payment = state.add_payment(Payment(**values), created_at=_T0)  # type: ignore[arg-type]
    return state, payment


def _dto(**overrides: object) -> PaymentWebhookEventDto:
    values: dict[str, object] = {
        "provider": PaymentProvider.STRIPE,
        "provider_event_id": "evt_1",
        "event_type": "payment_intent.succeeded",
        "kind": PaymentEventKind.PAYMENT_SUCCEEDED,
        "occurred_at": _T0,
        "environment": PaymentEnvironment.TEST,
        "payload": {"id": "evt_1"},
        "provider_payment_id": "pi_test_123",
        "payment_id": 1,
        "confirmed_at": _T0,
        "amount_centavos": 9_900,
        "currency": "mxn",
    }
    values.update(overrides)
    return PaymentWebhookEventDto(**values)  # type: ignore[arg-type]


def _use_case(
    state: Phase4State, dto: PaymentWebhookEventDto, *, valid: bool = True
) -> HandleStripeWebhookUseCase:
    return HandleStripeWebhookUseCase(
        unit_of_work_factory=lambda: FakeUnitOfWork(state),
        webhook_handler=FakeWebhookHandler(dto, valid=valid),
        period_calculator=PeriodCalculator("America/Mexico_City"),
        expected_environment=PaymentEnvironment.TEST,
    )


def _run(use_case: HandleStripeWebhookUseCase):
    return asyncio.run(
        use_case.execute(headers={}, raw_body=b"{}", now=_T0)
    )


def test_succeeded_activates_subscription_with_snapshot() -> None:
    state, payment = _state_with_payment()

    result = _run(_use_case(state, _dto()))

    assert result.outcome is PaymentEventOutcome.PROCESSED
    assert payment.status is PaymentStatus.SUCCEEDED
    assert payment.confirmed_at == _T0
    assert payment.period_start == _T0
    assert payment.period_end == datetime(
        2027, 1, 21, 18, 0, tzinfo=timezone.utc
    )

    subscription = state.subscriptions[_USER_ID]
    assert subscription.plan_code is PlanCode.EMPRENDEDOR
    assert subscription.first_paid_at == _T0
    assert subscription.contracted_invoices_limit == 7
    assert subscription.current_period_end == payment.period_end


def test_duplicate_event_does_not_reactivate() -> None:
    state, payment = _state_with_payment()
    use_case = _use_case(state, _dto())

    first = _run(use_case)
    subscription = state.subscriptions[_USER_ID]
    period_end = subscription.current_period_end
    second = _run(use_case)

    assert first.duplicate is False
    assert second.duplicate is True
    assert subscription.current_period_end == period_end
    assert subscription.first_paid_at == _T0
    assert payment.status is PaymentStatus.SUCCEEDED


def test_invalid_signature_persists_nothing() -> None:
    state, payment = _state_with_payment()

    with pytest.raises(PaymentWebhookSignatureInvalidError):
        _run(_use_case(state, _dto(), valid=False))

    assert state.events == {}
    assert payment.status is PaymentStatus.PENDING


def test_livemode_mismatch_is_ignored_without_effects() -> None:
    state, payment = _state_with_payment()

    result = _run(
        _use_case(state, _dto(environment=PaymentEnvironment.LIVE))
    )

    assert result.outcome is PaymentEventOutcome.IGNORED
    assert payment.status is PaymentStatus.PENDING
    assert _USER_ID not in state.subscriptions


@pytest.mark.parametrize(
    "event_type", ["charge.refunded", "charge.dispute.created", "invoice.paid"]
)
def test_unknown_events_are_ignored(event_type: str) -> None:
    state, payment = _state_with_payment()

    result = _run(
        _use_case(
            state,
            _dto(
                event_type=event_type,
                kind=PaymentEventKind.UNKNOWN,
                provider_payment_id=None,
                payment_id=None,
            ),
        )
    )

    assert result.outcome is PaymentEventOutcome.IGNORED
    assert payment.status is PaymentStatus.PENDING


def test_payment_failed_then_succeeded_newer_activates() -> None:
    state, payment = _state_with_payment()
    failed = _dto(
        provider_event_id="evt_failed",
        event_type="payment_intent.payment_failed",
        kind=PaymentEventKind.PAYMENT_FAILED,
        occurred_at=_T0,
        confirmed_at=None,
        failure_code="card_declined",
        failure_message="Your card was declined.",
    )
    _run(_use_case(state, failed))
    assert payment.status is PaymentStatus.FAILED
    assert _USER_ID not in state.subscriptions

    succeeded_at = _T0 + timedelta(minutes=10)
    result = _run(
        _use_case(
            state,
            _dto(
                provider_event_id="evt_succeeded",
                occurred_at=succeeded_at,
                confirmed_at=succeeded_at,
            ),
        )
    )

    assert result.outcome is PaymentEventOutcome.PROCESSED
    assert payment.status is PaymentStatus.SUCCEEDED
    assert state.subscriptions[_USER_ID].first_paid_at == succeeded_at


def test_out_of_order_failed_does_not_regress_succeeded() -> None:
    state, payment = _state_with_payment()
    _run(_use_case(state, _dto()))

    result = _run(
        _use_case(
            state,
            _dto(
                provider_event_id="evt_old_failed",
                event_type="payment_intent.payment_failed",
                kind=PaymentEventKind.PAYMENT_FAILED,
                occurred_at=_T0 - timedelta(minutes=5),
                confirmed_at=None,
            ),
        )
    )

    assert result.outcome is PaymentEventOutcome.IGNORED
    assert payment.status is PaymentStatus.SUCCEEDED


def test_canceled_does_not_activate() -> None:
    state, payment = _state_with_payment()

    result = _run(
        _use_case(
            state,
            _dto(
                event_type="payment_intent.canceled",
                kind=PaymentEventKind.PAYMENT_CANCELED,
                confirmed_at=None,
            ),
        )
    )

    assert result.outcome is PaymentEventOutcome.PROCESSED
    assert payment.status is PaymentStatus.CANCELED
    assert _USER_ID not in state.subscriptions


def test_amount_mismatch_goes_to_review_without_activation() -> None:
    state, payment = _state_with_payment()

    result = _run(_use_case(state, _dto(amount_centavos=100)))

    assert result.outcome is PaymentEventOutcome.PROCESSED
    assert payment.status is PaymentStatus.REVIEW
    assert _USER_ID not in state.subscriptions


def test_metadata_fallback_recovers_payment_without_provider_id() -> None:
    state, payment = _state_with_payment(provider_payment_id=None)

    result = _run(_use_case(state, _dto()))

    assert result.outcome is PaymentEventOutcome.PROCESSED
    assert payment.provider_payment_id == "pi_test_123"
    assert payment.status is PaymentStatus.SUCCEEDED


def test_event_without_payment_is_ignored() -> None:
    state = Phase4State()

    result = _run(
        _use_case(
            state,
            _dto(provider_payment_id="pi_unknown", payment_id=None),
        )
    )

    assert result.outcome is PaymentEventOutcome.IGNORED
    assert state.subscriptions == {}
