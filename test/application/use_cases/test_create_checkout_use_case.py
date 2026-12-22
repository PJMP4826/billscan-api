import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from src.application.use_cases.create_checkout_use_case import (
    CreateCheckoutUseCase,
)
from src.application.dtos.provider_payment_status_dto import (
    ProviderPaymentStatusDto,
)
from src.domain.entities.payment import Payment
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.provider_payment_state import ProviderPaymentState
from src.domain.enums.subscription_status import SubscriptionStatus
from src.domain.errors.payment_error import (
    PaymentProviderError,
    PaymentReviewInProgressError,
)
from src.domain.errors.plan_error import InvalidPlanCodeError
from src.domain.errors.subscription_error import ActiveSubscriptionExistsError
from src.domain.value_objects.user_id import UserId
from src.infrastructure.adapters.catalog.hardcoded_plan_catalog_adapter import (
    HardcodedPlanCatalogAdapter,
)
from phase4_fakes import (
    FakePaymentGateway,
    FakeUnitOfWork,
    Phase4State,
)

_USER_ID = "user_123"
_T0 = datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc)


def _use_case(
    state: Phase4State, gateway: FakePaymentGateway | None = None
) -> CreateCheckoutUseCase:
    return CreateCheckoutUseCase(
        unit_of_work_factory=lambda: FakeUnitOfWork(state),
        plan_catalog=HardcodedPlanCatalogAdapter(),
        payment_gateway=gateway or FakePaymentGateway(),
        provider=PaymentProvider.STRIPE,
        checkout_ttl_seconds=900,
    )


def test_checkout_creates_pending_payment_with_snapshot_and_token() -> None:
    state = Phase4State()
    gateway = FakePaymentGateway()

    result = asyncio.run(
        _use_case(state, gateway).execute(
            UserId(_USER_ID), "emprendedor", now=_T0
        )
    )

    assert result.status is PaymentStatus.PENDING
    assert result.amount_centavos == 9_900
    assert result.currency == "mxn"
    assert result.provider_payment_id == "pi_test_123"
    assert result.checkout_token == "pi_test_123_secret_abc"

    payment = state.payments[result.payment_id]
    assert payment.contracted_invoices_limit == 10
    assert payment.metadata["payment_id"] == str(payment.id)
    assert payment.metadata["user_id"] == _USER_ID
    assert payment.metadata["plan_code"] == "emprendedor"

    assert len(gateway.requests) == 1
    assert gateway.requests[0].amount_centavos == 9_900
    assert gateway.requests[0].idempotency_key == payment.idempotency_key


def test_checkout_reuses_pending_payment_with_token() -> None:
    state = Phase4State()
    gateway = FakePaymentGateway()
    use_case = _use_case(state, gateway)

    first = asyncio.run(
        use_case.execute(UserId(_USER_ID), "standard", now=_T0)
    )
    second = asyncio.run(
        use_case.execute(
            UserId(_USER_ID), "standard", now=_T0 + timedelta(minutes=5)
        )
    )

    assert second.payment_id == first.payment_id
    assert second.checkout_token == first.checkout_token
    assert len(gateway.requests) == 1
    assert len(state.payments) == 1


def test_checkout_rejects_active_paid_subscription() -> None:
    state = Phase4State()
    state.subscriptions[_USER_ID] = UserSubscription(
        user_id=_USER_ID,
        plan_code=PlanCode.PRO,
        status=SubscriptionStatus.ACTIVE,
        current_period_start=_T0 - timedelta(days=1),
        current_period_end=_T0 + timedelta(days=29),
        first_paid_at=_T0 - timedelta(days=1),
        contracted_invoices_limit=80,
    )

    with pytest.raises(ActiveSubscriptionExistsError):
        asyncio.run(
            _use_case(state).execute(UserId(_USER_ID), "plus", now=_T0)
        )


def test_checkout_rejects_when_payment_in_review() -> None:
    state = Phase4State()
    state.add_payment(
        Payment(
            user_id=_USER_ID,
            plan_code=PlanCode.STANDARD,
            amount_centavos=24_900,
            contracted_invoices_limit=30,
            provider=PaymentProvider.STRIPE,
            status=PaymentStatus.REVIEW,
            provider_payment_id="pi_review",
        ),
        created_at=_T0,
    )

    with pytest.raises(PaymentReviewInProgressError):
        asyncio.run(
            _use_case(state).execute(UserId(_USER_ID), "standard", now=_T0)
        )


@pytest.mark.parametrize("plan_code", ["free", "no-existe", ""])
def test_checkout_rejects_invalid_plan_code(plan_code: str) -> None:
    with pytest.raises(InvalidPlanCodeError):
        asyncio.run(
            _use_case(Phase4State()).execute(
                UserId(_USER_ID), plan_code, now=_T0
            )
        )


def test_provider_error_keeps_payment_pending() -> None:
    state = Phase4State()
    gateway = FakePaymentGateway(
        outcomes=[
            PaymentProviderError(
                error_code="STRIPE_INVALID_REQUEST",
                details={"failure_message": "Invalid amount."},
            )
        ]
    )

    with pytest.raises(PaymentProviderError):
        asyncio.run(
            _use_case(state, gateway).execute(
                UserId(_USER_ID), "emprendedor", now=_T0
            )
        )
    payment = next(iter(state.payments.values()))
    payment = next(iter(state.payments.values()))
    assert payment.status is PaymentStatus.PENDING
    assert payment.failed_at is None
    assert state.subscriptions[_USER_ID].first_paid_at is None


def test_provider_error_retry_reuses_idempotency_key() -> None:
    state = Phase4State()
    gateway = FakePaymentGateway(
        outcomes=[
            PaymentProviderError(
                error_code="STRIPE_API_CONNECTION_ERROR",
                details={"failure_message": "Network error."},
            )
        ]
    )
    use_case = _use_case(state, gateway)

    with pytest.raises(PaymentProviderError):
        asyncio.run(
            use_case.execute(UserId(_USER_ID), "emprendedor", now=_T0)
        )

    payment = next(iter(state.payments.values()))
    assert payment.status is PaymentStatus.PENDING
    assert payment.provider_payment_id is None

    # Reintento fuera del TTL: sin provider_payment_id sigue reutilizable
    # y se recupera con la misma idempotency_key.
    result = asyncio.run(
        use_case.execute(
            UserId(_USER_ID), "emprendedor", now=_T0 + timedelta(hours=2)
        )
    )

    assert result.payment_id == payment.id
    assert len(state.payments) == 1
    assert len(gateway.requests) == 2
    assert (
        gateway.requests[0].idempotency_key
        == gateway.requests[1].idempotency_key
    )


def _status(
    *,
    provider_payment_id: str = "pi_test_123",
    state: ProviderPaymentState,
    amount_centavos: int = 9_900,
    currency: str = "mxn",
) -> ProviderPaymentStatusDto:
    return ProviderPaymentStatusDto(
        provider=PaymentProvider.STRIPE,
        provider_payment_id=provider_payment_id,
        state=state,
        amount_centavos=amount_centavos,
        currency=currency,
    )


def test_checkout_reconciles_succeeded_intent_without_returning_token() -> None:
    state = Phase4State()
    gateway = FakePaymentGateway()
    use_case = _use_case(state, gateway)
    first = asyncio.run(
        use_case.execute(UserId(_USER_ID), "emprendedor", now=_T0)
    )
    second_now = _T0 + timedelta(minutes=5)
    gateway.retrieve_outcomes.append(
        _status(state=ProviderPaymentState.SUCCEEDED)
    )

    with pytest.raises(ActiveSubscriptionExistsError):
        asyncio.run(
            use_case.execute(
                UserId(_USER_ID), "emprendedor", now=second_now
            )
        )

    payment = state.payments[first.payment_id]
    assert payment.status is PaymentStatus.SUCCEEDED
    assert payment.confirmed_at == second_now
    assert len(gateway.requests) == 1
    assert gateway.status_requests == ["pi_test_123"]
    subscription = state.subscriptions[_USER_ID]
    assert subscription.is_paid
    assert subscription.first_paid_at == second_now
    assert subscription.contracted_invoices_limit == 10


def test_checkout_canceled_intent_creates_new_payment() -> None:
    state = Phase4State()
    gateway = FakePaymentGateway()
    use_case = _use_case(state, gateway)
    first = asyncio.run(
        use_case.execute(UserId(_USER_ID), "emprendedor", now=_T0)
    )
    second_now = _T0 + timedelta(minutes=5)
    gateway.retrieve_outcomes.append(
        _status(state=ProviderPaymentState.CANCELED)
    )

    second = asyncio.run(
        use_case.execute(
            UserId(_USER_ID), "emprendedor", now=second_now
        )
    )

    old_payment = state.payments[first.payment_id]
    new_payment = state.payments[second.payment_id]
    assert old_payment.status is PaymentStatus.CANCELED
    assert old_payment.canceled_at == second_now
    assert new_payment.status is PaymentStatus.PENDING
    assert second.payment_id != first.payment_id
    assert second.provider_payment_id != first.provider_payment_id
    assert second.checkout_token != first.checkout_token
    assert len(state.payments) == 2
    assert len(gateway.requests) == 2
    assert (
        gateway.requests[0].idempotency_key
        != gateway.requests[1].idempotency_key
    )
    assert gateway.status_requests == ["pi_test_123"]


def test_checkout_retrieve_failure_keeps_pending_without_token() -> None:
    state = Phase4State()
    gateway = FakePaymentGateway()
    use_case = _use_case(state, gateway)
    first = asyncio.run(
        use_case.execute(UserId(_USER_ID), "emprendedor", now=_T0)
    )
    gateway.retrieve_outcomes.append(
        PaymentProviderError(error_code="STRIPE_API_CONNECTION_ERROR")
    )

    with pytest.raises(PaymentProviderError):
        asyncio.run(
            use_case.execute(
                UserId(_USER_ID),
                "emprendedor",
                now=_T0 + timedelta(minutes=5),
            )
        )

    payment = state.payments[first.payment_id]
    assert payment.status is PaymentStatus.PENDING
    assert len(gateway.requests) == 1
    assert gateway.status_requests == ["pi_test_123"]
    assert not state.subscriptions[_USER_ID].is_paid


def test_checkout_succeeded_amount_mismatch_goes_to_review() -> None:
    state = Phase4State()
    gateway = FakePaymentGateway()
    use_case = _use_case(state, gateway)
    first = asyncio.run(
        use_case.execute(UserId(_USER_ID), "emprendedor", now=_T0)
    )
    gateway.retrieve_outcomes.append(
        _status(
            state=ProviderPaymentState.SUCCEEDED,
            amount_centavos=100,
        )
    )

    with pytest.raises(PaymentReviewInProgressError):
        asyncio.run(
            use_case.execute(
                UserId(_USER_ID),
                "emprendedor",
                now=_T0 + timedelta(minutes=5),
            )
        )

    payment = state.payments[first.payment_id]
    assert payment.status is PaymentStatus.REVIEW
    assert not state.subscriptions[_USER_ID].is_paid
    assert len(gateway.requests) == 1


def test_checkout_webhook_wins_create_race_without_returning_token() -> None:
    state = Phase4State()

    class _WebhookWinsGateway(FakePaymentGateway):
        async def create_payment(self, request):
            session = await super().create_payment(request)
            payment = state.payments[request.payment_id]
            payment.mark_succeeded(
                _T0, _T0 + timedelta(days=30), _T0
            )
            return session

    gateway = _WebhookWinsGateway()

    with pytest.raises(ActiveSubscriptionExistsError):
        asyncio.run(
            _use_case(state, gateway).execute(
                UserId(_USER_ID), "emprendedor", now=_T0
            )
        )

    payment = next(iter(state.payments.values()))
    assert payment.status is PaymentStatus.SUCCEEDED
    assert payment.provider_payment_id is None
    assert len(gateway.requests) == 1
