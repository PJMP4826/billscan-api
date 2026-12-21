from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from src.application.use_cases.claim_free_rfc_use_case import ClaimFreeRfcUseCase
from src.application.use_cases.reserve_invoice_quota_use_case import (
    ReserveInvoiceQuotaUseCase,
)
from src.domain.entities.free_rfc_claim import FreeRfcClaim
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.invoice_quota_status import InvoiceQuotaStatus
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.plan_periodicity import PlanPeriodicity
from src.domain.ports.plan_catalog_port import PlanCatalogPort
from src.domain.services.entitlement_policy import EntitlementPolicy
from src.domain.value_objects.limit_value import LimitValue
from src.domain.value_objects.plan import Plan
from src.domain.value_objects.plan_offer import PlanOffer

_IN_USE = {
    InvoiceQuotaStatus.RESERVED.value,
    InvoiceQuotaStatus.CONSUMED.value,
}


@dataclass
class Phase2State:
    subscriptions: dict[str, UserSubscription] = field(default_factory=dict)
    claims: dict[str, FreeRfcClaim] = field(default_factory=dict)
    usages: dict[int, dict[str, Any]] = field(default_factory=dict)
    fiscal_rows: dict[str, dict[str, Any]] = field(default_factory=dict)
    next_claim_id: int = 1
    next_fiscal_id: int = 1


class FakeUserSubscriptionRepository:
    def __init__(self, state: Phase2State) -> None:
        self._state = state

    async def insert_free_if_not_exists(self, user_id: str) -> UserSubscription:
        if user_id not in self._state.subscriptions:
            self._state.subscriptions[user_id] = UserSubscription(user_id=user_id)
        return self._state.subscriptions[user_id]

    async def get_by_user_id(
        self, user_id: str, *, for_update: bool = False
    ) -> UserSubscription | None:
        return self._state.subscriptions.get(user_id)

    async def save(self, subscription: UserSubscription) -> None:
        self._state.subscriptions[subscription.user_id] = subscription


class FakeFreeRfcClaimRepository:
    def __init__(self, state: Phase2State) -> None:
        self._state = state

    async def find_by_rfc_hash(
        self, rfc_hash: str, *, for_update: bool = False
    ) -> FreeRfcClaim | None:
        return self._state.claims.get(rfc_hash)

    async def find_by_user_id(self, user_id: str) -> FreeRfcClaim | None:
        return next(
            (
                claim
                for claim in self._state.claims.values()
                if claim.user_id == user_id
            ),
            None,
        )

    async def claim_or_get(
        self, *, rfc_hash: str, user_id: str, first_receipt_id: int
    ) -> tuple[FreeRfcClaim, bool]:
        existing = self._state.claims.get(rfc_hash)
        if existing is not None:
            return existing, False
        claim = FreeRfcClaim(
            id=self._state.next_claim_id,
            rfc_hash=rfc_hash,
            user_id=user_id,
            first_receipt_id=first_receipt_id,
        )
        self._state.next_claim_id += 1
        self._state.claims[rfc_hash] = claim
        return claim, True


class FakeInvoiceQuotaRepository:
    def __init__(self, state: Phase2State) -> None:
        self._state = state

    def _in_use(
        self, user_id: str, period_start: datetime | None
    ) -> list[dict[str, Any]]:
        return [
            usage
            for usage in self._state.usages.values()
            if usage["user_id"] == user_id
            and usage["period_start"] == period_start
            and usage["status"] in _IN_USE
        ]

    async def try_reserve(
        self,
        *,
        user_id: str,
        period_start: datetime | None,
        rfc_hash: str,
        receipt_id: int,
        max_invoices: int,
    ) -> bool:
        existing = self._state.usages.get(receipt_id)
        if existing is not None and existing["status"] in _IN_USE:
            return True
        if max_invoices <= 0:
            return False
        if len(self._in_use(user_id, period_start)) >= max_invoices:
            return False
        self._state.usages[receipt_id] = {
            "user_id": user_id,
            "period_start": period_start,
            "rfc_hash": rfc_hash,
            "receipt_id": receipt_id,
            "status": InvoiceQuotaStatus.RESERVED.value,
        }
        return True

    async def release(self, receipt_id: int) -> None:
        usage = self._state.usages.get(receipt_id)
        if (
            usage is not None
            and usage["status"] != InvoiceQuotaStatus.CONSUMED.value
        ):
            usage["status"] = InvoiceQuotaStatus.RELEASED.value

    async def mark_consumed(self, receipt_id: int) -> None:
        usage = self._state.usages.get(receipt_id)
        if usage is not None:
            usage["status"] = InvoiceQuotaStatus.CONSUMED.value

    async def count_in_use(
        self, *, user_id: str, period_start: datetime | None
    ) -> int:
        return len(self._in_use(user_id, period_start))


class FakeFiscalInfoRepository:
    def __init__(self, state: Phase2State) -> None:
        self._state = state

    async def upsert_fiscal_info(self, **kwargs: Any) -> tuple[int, bool]:
        user_id = kwargs["user_id"]
        created = user_id not in self._state.fiscal_rows
        if created:
            row_id = self._state.next_fiscal_id
            self._state.next_fiscal_id += 1
        else:
            row_id = self._state.fiscal_rows[user_id]["id"]
        self._state.fiscal_rows[user_id] = {"id": row_id, **kwargs}
        return row_id, created

    async def get_rfc_hash_by_user_id(self, user_id: str) -> str | None:
        row = self._state.fiscal_rows.get(user_id)
        return row["rfc_hash"] if row else None

    async def replace_regimens(self, fiscal_info_id: int, regimens: list) -> None:
        return None

    async def get_latest_by_user_id(self, user_id: str) -> dict[str, Any]:
        raise NotImplementedError

    async def get_rfc_by_user_id(self, user_id: str) -> str:
        raise NotImplementedError

    async def get_regimens_by_user_id(self, user_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def has_fiscal_info(self, user_id: str) -> bool:
        return user_id in self._state.fiscal_rows


class FakeUnitOfWork:
    def __init__(self, state: Phase2State) -> None:
        self._state = state
        self._snapshot: Phase2State | None = None
        self.user_subscriptions = FakeUserSubscriptionRepository(state)
        self.free_rfc_claims = FakeFreeRfcClaimRepository(state)
        self.invoice_quotas = FakeInvoiceQuotaRepository(state)
        self.fiscal_info = FakeFiscalInfoRepository(state)

    async def __aenter__(self) -> "FakeUnitOfWork":
        import copy

        self._snapshot = copy.deepcopy(self._state)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None and self._snapshot is not None:
            self._state.subscriptions = self._snapshot.subscriptions
            self._state.claims = self._snapshot.claims
            self._state.usages = self._snapshot.usages
            self._state.fiscal_rows = self._snapshot.fiscal_rows
            self._state.next_claim_id = self._snapshot.next_claim_id
            self._state.next_fiscal_id = self._snapshot.next_fiscal_id
        self._snapshot = None


class FakePlanCatalog(PlanCatalogPort):
    def __init__(self, free_limit: int = 3) -> None:
        self.free_limit = free_limit

    async def list_offers(self):
        return (await self.get_default_offer(),)

    async def get_offer(self, code: str | PlanCode) -> PlanOffer:
        return await self.get_default_offer()

    async def get_default_offer(self) -> PlanOffer:
        return PlanOffer(
            plan=Plan(
                code=PlanCode.FREE,
                name="Prueba gratis",
                periodicity=PlanPeriodicity.LIFETIME,
                limit=LimitValue(max_invoices=self.free_limit),
            ),
            description="Plan gratuito de prueba.",
            price=None,
        )


class Phase2Stack:
    def __init__(self, free_limit: int = 3) -> None:
        self.state = Phase2State()
        self.catalog = FakePlanCatalog(free_limit=free_limit)
        self.claim_repository = FakeFreeRfcClaimRepository(self.state)
        self.claim_use_case = ClaimFreeRfcUseCase(
            claim_repository=self.claim_repository
        )
        self.reserve_use_case = ReserveInvoiceQuotaUseCase(
            unit_of_work_factory=lambda: FakeUnitOfWork(self.state),
            entitlement_policy=EntitlementPolicy(),
            plan_catalog=self.catalog,
            claim_free_rfc_use_case=self.claim_use_case,
        )


def make_hash(char: str) -> str:
    return char * 64
