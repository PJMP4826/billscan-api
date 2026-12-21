from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.domain.value_objects.plan_offer import PlanOffer


@dataclass(frozen=True)
class SubscriptionPlanDto:
    code: str
    name: str
    periodicity: str

    @classmethod
    def from_offer(cls, offer: PlanOffer) -> "SubscriptionPlanDto":
        return cls(
            code=offer.code.value,
            name=offer.name,
            periodicity=offer.periodicity.value,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "periodicity": self.periodicity,
        }


@dataclass(frozen=True)
class SubscriptionDetailsDto:
    status: str
    plan_code: str
    current_period_start: datetime | None
    current_period_end: datetime | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "plan_code": self.plan_code,
            "current_period_start": (
                self.current_period_start.isoformat()
                if self.current_period_start is not None
                else None
            ),
            "current_period_end": (
                self.current_period_end.isoformat()
                if self.current_period_end is not None
                else None
            ),
        }


@dataclass(frozen=True)
class InvoiceQuotaUsageDto:
    limit: int
    used: int
    remaining: int

    def to_dict(self) -> dict[str, int]:
        return {
            "limit": self.limit,
            "used": self.used,
            "remaining": self.remaining,
        }


@dataclass(frozen=True)
class SubscriptionLimitsDto:
    invoices_per_period: InvoiceQuotaUsageDto | None

    def to_dict(self) -> dict[str, Any]:
        if self.invoices_per_period is None:
            return {}
        return {
            "invoices_per_period": self.invoices_per_period.to_dict(),
        }


@dataclass(frozen=True)
class SubscriptionDto:
    plan: SubscriptionPlanDto | None
    subscription: SubscriptionDetailsDto
    limits: SubscriptionLimitsDto

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan": self.plan.to_dict() if self.plan is not None else None,
            "subscription": self.subscription.to_dict(),
            "limits": self.limits.to_dict(),
        }
