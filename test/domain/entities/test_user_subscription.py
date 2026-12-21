from datetime import datetime, timedelta, timezone

import pytest

from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.subscription_status import SubscriptionStatus

UTC = timezone.utc
T0 = datetime(2026, 1, 31, 18, 30, tzinfo=UTC)


def _paid_subscription() -> UserSubscription:
    subscription = UserSubscription(user_id="user_1")
    subscription.activate_paid(
        plan_code=PlanCode.PRO,
        period_start=T0,
        period_end=T0 + timedelta(days=28),
        confirmed_at=T0,
        contracted_invoices_limit=80,
    )
    return subscription


def test_new_user_starts_on_free_with_null_dates():
    subscription = UserSubscription(user_id="user_1")

    assert subscription.plan_code is PlanCode.FREE
    assert subscription.status is SubscriptionStatus.ACTIVE
    assert subscription.current_period_start is None
    assert subscription.current_period_end is None
    assert subscription.first_paid_at is None
    assert subscription.contracted_invoices_limit is None
    assert subscription.is_free_eligible is True
    assert subscription.is_paid is False


def test_free_subscription_cannot_have_period_dates():
    with pytest.raises(ValueError):
        UserSubscription(
            user_id="user_1",
            current_period_start=T0,
            current_period_end=T0 + timedelta(days=28),
        )


def test_free_subscription_cannot_have_contracted_invoices_limit():
    with pytest.raises(ValueError, match="contracted_invoices_limit"):
        UserSubscription(user_id="user_1", contracted_invoices_limit=3)


def test_free_subscription_cannot_expire():
    subscription = UserSubscription(user_id="user_1")

    with pytest.raises(ValueError, match="FREE"):
        subscription.expire()


def test_activate_paid_sets_plan_period_and_first_paid_at():
    subscription = _paid_subscription()

    assert subscription.plan_code is PlanCode.PRO
    assert subscription.status is SubscriptionStatus.ACTIVE
    assert subscription.current_period_start == T0
    assert subscription.current_period_end == T0 + timedelta(days=28)
    assert subscription.first_paid_at == T0
    assert subscription.contracted_invoices_limit == 80
    assert subscription.is_free_eligible is False
    assert subscription.is_paid is True


def test_activate_paid_does_not_overwrite_first_paid_at():
    subscription = _paid_subscription()
    later = T0 + timedelta(days=40)

    subscription.activate_paid(
        plan_code=PlanCode.PLUS,
        period_start=later,
        period_end=later + timedelta(days=28),
        confirmed_at=later,
        contracted_invoices_limit=200,
    )

    assert subscription.first_paid_at == T0
    assert subscription.plan_code is PlanCode.PLUS
    assert subscription.contracted_invoices_limit == 200


def test_expire_marks_expired_and_keeps_last_plan_and_dates():
    subscription = _paid_subscription()
    period_end = subscription.current_period_end

    subscription.expire(now=period_end)

    assert subscription.status is SubscriptionStatus.EXPIRED
    assert subscription.plan_code is PlanCode.PRO
    assert subscription.current_period_end == period_end
    assert subscription.contracted_invoices_limit == 80
    assert subscription.is_free_eligible is False


def test_expire_before_period_end_is_rejected():
    subscription = _paid_subscription()

    with pytest.raises(ValueError, match="before current_period_end"):
        subscription.expire(now=T0 + timedelta(days=1))


def test_is_expired_at_compares_with_period_end():
    subscription = _paid_subscription()
    period_end = subscription.current_period_end

    assert subscription.is_expired_at(period_end - timedelta(seconds=1)) is False
    assert subscription.is_expired_at(period_end) is True


def test_paid_subscription_requires_first_paid_at():
    with pytest.raises(ValueError, match="first_paid_at"):
        UserSubscription(
            user_id="user_1",
            plan_code=PlanCode.STANDARD,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=T0,
            current_period_end=T0 + timedelta(days=28),
            first_paid_at=None,
            contracted_invoices_limit=30,
        )


def test_paid_subscription_requires_positive_contracted_invoices_limit():
    with pytest.raises(ValueError, match="contracted_invoices_limit"):
        UserSubscription(
            user_id="user_1",
            plan_code=PlanCode.STANDARD,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=T0,
            current_period_end=T0 + timedelta(days=28),
            first_paid_at=T0,
        )


def test_activate_paid_rejects_invalid_contracted_invoices_limit():
    subscription = UserSubscription(user_id="user_1")

    for invalid_limit in (0, -10, True):
        with pytest.raises(ValueError, match="contracted_invoices_limit"):
            subscription.activate_paid(
                plan_code=PlanCode.STANDARD,
                period_start=T0,
                period_end=T0 + timedelta(days=28),
                confirmed_at=T0,
                contracted_invoices_limit=invalid_limit,
            )
