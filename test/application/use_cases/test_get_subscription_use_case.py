import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from phase2_fakes import FakeUnitOfWork, Phase2State
from src.application.use_cases.get_subscription_use_case import (
    GetSubscriptionUseCase,
)
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.invoice_quota_status import InvoiceQuotaStatus
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.subscription_status import SubscriptionStatus
from src.domain.errors.plan_error import (
    PlanCatalogError,
    PlanNotFoundInCatalogError,
)
from src.domain.errors.subscription_error import SubscriptionReadError
from src.domain.ports.plan_catalog_port import PlanCatalogPort
from src.domain.services.entitlement_policy import EntitlementPolicy
from src.domain.value_objects.user_id import UserId
from src.infrastructure.adapters.catalog.hardcoded_plan_catalog_adapter import (
    HardcodedPlanCatalogAdapter,
)

_USER_ID = "user_1"
_T0 = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
_T1 = _T0 + timedelta(days=30)


class _MissingPaidPlanCatalog(PlanCatalogPort):
    def __init__(self) -> None:
        self._delegate = HardcodedPlanCatalogAdapter()

    async def list_offers(self):
        return await self._delegate.list_offers()

    async def get_offer(self, code):
        if code == PlanCode.STANDARD:
            raise ValueError("missing standard")
        return await self._delegate.get_offer(code)

    async def get_default_offer(self):
        return await self._delegate.get_default_offer()


class _FailingFreeCatalog(PlanCatalogPort):
    async def list_offers(self):
        raise RuntimeError("catalog down")

    async def get_offer(self, code):
        raise RuntimeError("catalog down")

    async def get_default_offer(self):
        raise RuntimeError("catalog down")


def _use_case(
    state: Phase2State,
    catalog: PlanCatalogPort | None = None,
) -> GetSubscriptionUseCase:
    return GetSubscriptionUseCase(
        unit_of_work_factory=lambda: FakeUnitOfWork(state),
        entitlement_policy=EntitlementPolicy(),
        plan_catalog=catalog or HardcodedPlanCatalogAdapter(),
    )


def _usage(
    *,
    user_id: str,
    period_start: datetime | None,
    receipt_id: int,
    status: InvoiceQuotaStatus = InvoiceQuotaStatus.RESERVED,
) -> dict:
    return {
        "user_id": user_id,
        "period_start": period_start,
        "rfc_hash": "a" * 64,
        "receipt_id": receipt_id,
        "status": status.value,
    }


def _paid_subscription(
    *,
    limit: int = 42,
    plan_code: PlanCode = PlanCode.STANDARD,
) -> UserSubscription:
    subscription = UserSubscription(user_id=_USER_ID)
    subscription.activate_paid(
        plan_code=plan_code,
        period_start=_T0,
        period_end=_T1,
        confirmed_at=_T0,
        contracted_invoices_limit=limit,
    )
    return subscription


def test_free_subscription_returns_null_dates_and_catalog_limit() -> None:
    state = Phase2State()
    state.usages[1] = _usage(
        user_id=_USER_ID,
        period_start=None,
        receipt_id=1,
        status=InvoiceQuotaStatus.CONSUMED,
    )
    state.usages[2] = _usage(
        user_id=_USER_ID, period_start=None, receipt_id=2
    )
    state.usages[3] = _usage(
        user_id=_USER_ID,
        period_start=None,
        receipt_id=3,
        status=InvoiceQuotaStatus.RELEASED,
    )
    state.usages[4] = _usage(
        user_id=_USER_ID, period_start=_T0, receipt_id=4
    )

    result = asyncio.run(_use_case(state).execute(UserId(_USER_ID), now=_T0))

    assert _USER_ID in state.subscriptions
    assert result.plan is not None
    assert result.plan.code == "free"
    assert result.plan.periodicity == "LIFETIME"
    assert result.subscription.status == "ACTIVE"
    assert result.subscription.plan_code == "free"
    assert result.subscription.current_period_start is None
    assert result.subscription.current_period_end is None
    assert result.limits.invoices_per_period is not None
    assert result.limits.invoices_per_period.limit == 3
    assert result.limits.invoices_per_period.used == 2
    assert result.limits.invoices_per_period.remaining == 1


def test_free_remaining_never_negative() -> None:
    state = Phase2State()
    for receipt_id in (1, 2, 3, 4):
        state.usages[receipt_id] = _usage(
            user_id=_USER_ID,
            period_start=None,
            receipt_id=receipt_id,
            status=InvoiceQuotaStatus.CONSUMED,
        )

    result = asyncio.run(_use_case(state).execute(UserId(_USER_ID), now=_T0))

    assert result.limits.invoices_per_period is not None
    assert result.limits.invoices_per_period.limit == 3
    assert result.limits.invoices_per_period.used == 4
    assert result.limits.invoices_per_period.remaining == 0


def test_paid_active_uses_contracted_limit_snapshot_and_current_period() -> None:
    state = Phase2State()
    state.subscriptions[_USER_ID] = _paid_subscription(limit=42)
    state.usages[1] = _usage(
        user_id=_USER_ID,
        period_start=_T0,
        receipt_id=1,
        status=InvoiceQuotaStatus.CONSUMED,
    )
    state.usages[2] = _usage(
        user_id=_USER_ID, period_start=_T0, receipt_id=2
    )
    state.usages[3] = _usage(
        user_id=_USER_ID,
        period_start=_T0 - timedelta(days=30),
        receipt_id=3,
    )

    result = asyncio.run(
        _use_case(state).execute(UserId(_USER_ID), now=_T0 + timedelta(days=1))
    )

    assert result.plan is not None
    assert result.plan.code == "standard"
    assert result.plan.name == "Standard"
    assert result.subscription.status == "ACTIVE"
    assert result.subscription.plan_code == "standard"
    assert result.subscription.current_period_start == _T0
    assert result.subscription.current_period_end == _T1
    assert result.limits.invoices_per_period is not None
    assert result.limits.invoices_per_period.limit == 42
    assert result.limits.invoices_per_period.used == 2
    assert result.limits.invoices_per_period.remaining == 40


def test_expired_subscription_is_persisted_and_returns_expired_shape() -> None:
    state = Phase2State()
    state.subscriptions[_USER_ID] = _paid_subscription(limit=42)

    result = asyncio.run(_use_case(state).execute(UserId(_USER_ID), now=_T1))

    subscription = state.subscriptions[_USER_ID]
    assert subscription.status is SubscriptionStatus.EXPIRED
    assert subscription.contracted_invoices_limit == 42
    assert result.plan is None
    assert result.subscription.status == "EXPIRED"
    assert result.subscription.plan_code == "standard"
    assert result.subscription.current_period_start == _T0
    assert result.subscription.current_period_end == _T1
    assert result.limits.invoices_per_period is None
    assert result.to_dict()["limits"] == {}


def test_missing_paid_plan_in_catalog_maps_to_plan_not_found() -> None:
    state = Phase2State()
    state.subscriptions[_USER_ID] = _paid_subscription()

    with pytest.raises(PlanNotFoundInCatalogError):
        asyncio.run(
            _use_case(state, catalog=_MissingPaidPlanCatalog()).execute(
                UserId(_USER_ID), now=_T0 + timedelta(days=1)
            )
        )


def test_catalog_failure_maps_to_plan_catalog_error() -> None:
    state = Phase2State()

    with pytest.raises(PlanCatalogError):
        asyncio.run(
            _use_case(state, catalog=_FailingFreeCatalog()).execute(
                UserId(_USER_ID), now=_T0
            )
        )


def test_repository_failure_maps_to_subscription_read_error() -> None:
    def _failing_unit_of_work():
        raise RuntimeError("db down")

    use_case = GetSubscriptionUseCase(
        unit_of_work_factory=_failing_unit_of_work,
        entitlement_policy=EntitlementPolicy(),
        plan_catalog=HardcodedPlanCatalogAdapter(),
    )

    with pytest.raises(SubscriptionReadError):
        asyncio.run(use_case.execute(UserId(_USER_ID), now=_T0))
