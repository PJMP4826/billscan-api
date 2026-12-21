import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from phase2_fakes import Phase2Stack, make_hash
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.subscription_status import SubscriptionStatus
from src.domain.errors.billing_error import InvoiceQuotaExceededError
from src.domain.errors.subscription_error import SubscriptionExpiredError

_USER_ID = "user_free"
_PAID_USER_ID = "user_paid"
_T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
_T1 = _T0 + timedelta(days=30)
_T2 = _T1 + timedelta(days=30)


def _set_paid_state(
    stack: Phase2Stack,
    *,
    user_id: str,
    limit: int,
    start: datetime = _T0,
    end: datetime = _T1,
) -> None:
    subscription = UserSubscription(user_id=user_id)
    subscription.activate_paid(
        plan_code=PlanCode.PRO,
        period_start=start,
        period_end=end,
        confirmed_at=start,
        contracted_invoices_limit=limit,
    )
    stack.state.subscriptions[user_id] = subscription


def test_free_consumes_catalog_limit_and_rejects_fourth_invoice():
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

    with pytest.raises(InvoiceQuotaExceededError) as exc_info:
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_ID,
                rfc_hash=rfc_hash,
                receipt_id=4,
                now=_T0,
            )
        )

    assert exc_info.value.details == {
        "limit": 3,
        "used": 3,
        "requested": 1,
        "remaining": 0,
        "quota_label": "gratis",
    }
    assert 4 not in stack.state.usages
    assert stack.state.claims[rfc_hash].first_receipt_id == 1


def test_free_uses_current_catalog_limit_separately_from_paid_periods():
    stack = Phase2Stack(free_limit=2)

    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_ID,
            rfc_hash=make_hash("a"),
            receipt_id=1,
            now=_T0,
        )
    )
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_ID,
            rfc_hash=make_hash("a"),
            receipt_id=2,
            now=_T0,
        )
    )
    with pytest.raises(InvoiceQuotaExceededError):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_ID,
                rfc_hash=make_hash("a"),
                receipt_id=3,
                now=_T0,
            )
        )

    # Un cambio del catálogo afecta nuevas resoluciones FREE.
    stack.catalog.free_limit = 1
    with pytest.raises(InvoiceQuotaExceededError) as exc_info:
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_ID,
                rfc_hash=make_hash("a"),
                receipt_id=3,
                now=_T0,
            )
        )
    assert exc_info.value.details["limit"] == 1


def test_paid_uses_subscription_snapshot_not_catalog_and_skips_claims():
    stack = Phase2Stack(free_limit=3)
    _set_paid_state(stack, user_id=_PAID_USER_ID, limit=2)
    rfc_hash = make_hash("b")

    for receipt_id in (10, 11):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_PAID_USER_ID,
                rfc_hash=rfc_hash,
                receipt_id=receipt_id,
                now=_T0 + timedelta(days=1),
            )
        )

    with pytest.raises(InvoiceQuotaExceededError) as exc_info:
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_PAID_USER_ID,
                rfc_hash=rfc_hash,
                receipt_id=12,
                now=_T0 + timedelta(days=1),
            )
        )

    assert exc_info.value.details == {
        "limit": 2,
        "used": 2,
        "requested": 1,
        "remaining": 0,
        "quota_label": "de tu plan",
    }
    assert stack.state.claims == {}
    assert all(
        usage["period_start"] == _T0 for usage in stack.state.usages.values()
    )

    # El cambio del catálogo no altera el snapshot contratado.
    stack.catalog.free_limit = 10
    subscription = stack.state.subscriptions[_PAID_USER_ID]
    assert subscription.contracted_invoices_limit == 2
    with pytest.raises(InvoiceQuotaExceededError) as exc_info:
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_PAID_USER_ID,
                rfc_hash=rfc_hash,
                receipt_id=12,
                now=_T0 + timedelta(days=1),
            )
        )
    assert exc_info.value.details["limit"] == 2


def test_free_and_paid_quotas_are_isolated_for_same_user():
    stack = Phase2Stack()
    rfc_hash = make_hash("c")
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_ID,
            rfc_hash=rfc_hash,
            receipt_id=1,
            now=_T0,
        )
    )

    stack.state.subscriptions[_USER_ID].activate_paid(
        plan_code=PlanCode.STANDARD,
        period_start=_T0,
        period_end=_T1,
        confirmed_at=_T0,
        contracted_invoices_limit=1,
    )
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_ID,
            rfc_hash=make_hash("d"),
            receipt_id=2,
            now=_T0 + timedelta(days=2),
        )
    )
    with pytest.raises(InvoiceQuotaExceededError):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_ID,
                rfc_hash=make_hash("d"),
                receipt_id=3,
                now=_T0 + timedelta(days=2),
            )
        )

    free_usage = stack.state.usages[1]
    paid_usage = stack.state.usages[2]
    assert free_usage["period_start"] is None
    assert paid_usage["period_start"] == _T0
    assert len(stack.state.claims) == 1


def test_expired_paid_user_is_blocked_and_persisted_without_becoming_free():
    stack = Phase2Stack()
    _set_paid_state(stack, user_id=_PAID_USER_ID, limit=3)
    expired_at = _T1 + timedelta(seconds=1)

    with pytest.raises(SubscriptionExpiredError) as exc_info:
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_PAID_USER_ID,
                rfc_hash=make_hash("e"),
                receipt_id=20,
                now=expired_at,
            )
        )

    assert exc_info.value.status_code == 403
    assert exc_info.value.error_code == "SUBSCRIPTION_EXPIRED"
    assert exc_info.value.details["requires_subscription"] is True
    subscription = stack.state.subscriptions[_PAID_USER_ID]
    assert subscription.status is SubscriptionStatus.EXPIRED
    assert subscription.plan_code is PlanCode.PRO
    assert subscription.first_paid_at == _T0
    assert stack.state.usages == {}
    assert stack.state.claims == {}

    # Un segundo intento sigue bloqueado y no pasa a FREE.
    with pytest.raises(SubscriptionExpiredError):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_PAID_USER_ID,
                rfc_hash=make_hash("e"),
                receipt_id=20,
                now=expired_at + timedelta(seconds=1),
            )
        )
    assert stack.state.subscriptions[_PAID_USER_ID].plan_code is PlanCode.PRO
    assert stack.state.subscriptions[_PAID_USER_ID].first_paid_at == _T0

