import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from phase2_fakes import Phase2Stack, make_hash
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.subscription_status import SubscriptionStatus
from src.domain.errors.billing_error import InvoiceQuotaExceededError
from src.domain.errors.subscription_error import SubscriptionExpiredError

_USER_ID = "expiring_user"
_T0 = datetime(2026, 3, 1, tzinfo=timezone.utc)
_T1 = _T0 + timedelta(days=30)
_T2 = _T1 + timedelta(days=30)


def _paid_subscription(
    *,
    user_id: str = _USER_ID,
    limit: int = 1,
    plan_code: PlanCode = PlanCode.PRO,
    start: datetime = _T0,
    end: datetime = _T1,
) -> UserSubscription:
    subscription = UserSubscription(user_id=user_id)
    subscription.activate_paid(
        plan_code=plan_code,
        period_start=start,
        period_end=end,
        confirmed_at=start,
        contracted_invoices_limit=limit,
    )
    return subscription


def test_check_subscription_persists_expiry_and_blocks_without_reserving():
    stack = Phase2Stack()
    subscription = _paid_subscription()
    stack.state.subscriptions[_USER_ID] = subscription

    with pytest.raises(SubscriptionExpiredError):
        asyncio.run(
            stack.reserve_use_case.check_subscription(
                user_id=_USER_ID,
                now=_T1 + timedelta(seconds=1),
            )
        )

    assert subscription.status is SubscriptionStatus.EXPIRED
    assert stack.state.usages == {}
    assert stack.state.claims == {}


def test_precheck_blocks_expired_user_and_does_not_reserve_or_claim():
    stack = Phase2Stack()
    stack.state.subscriptions[_USER_ID] = _paid_subscription()

    with pytest.raises(SubscriptionExpiredError):
        asyncio.run(
            stack.reserve_use_case.precheck(
                user_id=_USER_ID,
                rfc_hash=make_hash("a"),
                requested=1,
                now=_T1,
            )
        )

    assert stack.state.subscriptions[_USER_ID].status is SubscriptionStatus.EXPIRED
    assert stack.state.usages == {}
    assert stack.state.claims == {}


def test_precheck_rejects_batch_without_persisting_claim_or_reservation():
    stack = Phase2Stack()
    rfc_hash = make_hash("a")
    for receipt_id in (1, 2, 3):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_ID,
                rfc_hash=rfc_hash,
                receipt_id=receipt_id,
                now=_T0,
            )
        )
    claims_before = dict(stack.state.claims)

    with pytest.raises(InvoiceQuotaExceededError):
        asyncio.run(
            stack.reserve_use_case.precheck(
                user_id=_USER_ID,
                rfc_hash=rfc_hash,
                requested=1,
                now=_T0,
            )
        )

    assert stack.state.claims == claims_before
    assert set(stack.state.usages) == {1, 2, 3}


def test_expired_subscription_blocks_billing_until_renewal_opens_new_period():
    stack = Phase2Stack()
    stack.state.subscriptions[_USER_ID] = _paid_subscription(limit=1)
    rfc_hash = make_hash("b")

    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_ID,
            rfc_hash=rfc_hash,
            receipt_id=1,
            now=_T0 + timedelta(days=1),
        )
    )

    with pytest.raises(SubscriptionExpiredError):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_ID,
                rfc_hash=rfc_hash,
                receipt_id=2,
                now=_T1 + timedelta(seconds=1),
            )
        )

    subscription = stack.state.subscriptions[_USER_ID]
    assert subscription.status is SubscriptionStatus.EXPIRED
    assert stack.state.usages[1]["period_start"] == _T0
    assert 2 not in stack.state.usages

    # Renovación: nuevo periodo con snapshot actualizado; conserva first_paid_at.
    subscription.activate_paid(
        plan_code=PlanCode.STANDARD,
        period_start=_T1,
        period_end=_T2,
        confirmed_at=_T1,
        contracted_invoices_limit=1,
    )
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_ID,
            rfc_hash=rfc_hash,
            receipt_id=2,
            now=_T1 + timedelta(days=1),
        )
    )

    assert subscription.status is SubscriptionStatus.ACTIVE
    assert subscription.first_paid_at == _T0
    assert stack.state.usages[2]["period_start"] == _T1
    assert stack.state.usages[2]["user_id"] == _USER_ID

    # El consumo del periodo viejo no cuenta contra el nuevo.
    with pytest.raises(InvoiceQuotaExceededError):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_ID,
                rfc_hash=rfc_hash,
                receipt_id=3,
                now=_T1 + timedelta(days=1),
            )
        )
    assert 3 not in stack.state.usages


def test_expired_user_keeps_last_paid_plan_and_first_paid_at():
    stack = Phase2Stack()
    subscription = _paid_subscription(plan_code=PlanCode.PLUS, limit=5)
    stack.state.subscriptions[_USER_ID] = subscription

    with pytest.raises(SubscriptionExpiredError):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_ID,
                rfc_hash=make_hash("c"),
                receipt_id=9,
                now=_T1,
            )
        )

    assert subscription.status is SubscriptionStatus.EXPIRED
    assert subscription.plan_code is PlanCode.PLUS
    assert subscription.contracted_invoices_limit == 5
    assert subscription.current_period_start == _T0
    assert subscription.current_period_end == _T1
    assert subscription.first_paid_at == _T0
